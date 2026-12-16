"""Re-integrate the public B06 matched cruise comparison from original AVL strips."""

from argparse import ArgumentParser
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
from math import cos, fsum, isfinite, radians, sin
from pathlib import Path
import re
from subprocess import check_output
from tarfile import open as tar_open
from zipfile import ZipFile

from tools.fw_m3_balance_audit import assignments, table
from tools.fw_m8.deck import build_deck
from tools.fw_m8.mass import FILES, reconstruct_model
from tools.fw_m8.physics import (
    _leading_edges,
    _surface_tables,
    check_native_capture,
    close,
    midpoint,
    require,
    vector,
)


ROOT = Path(__file__).resolve().parents[5]
ARCHIVE_REVISION = "522e185110df5a48c15f5c48259f584b3d119eb6"
ARCHIVE_PATH = "docs/studies/fw-integration/m7/workflow/b06/archive"
MANIFEST_SHA256 = "b8b399c575033b84f3e6b5588ddf0146a5a8b61570114fc14380e67350fac011"
COMPARISON = "22420cd2311bcda69c463e0ed33a4ccd640bd5e7"
COMPARISON_SHA256 = "9e0db8f257091ae6a4555abb52f54553bc9606f24011d33cd9fb3ba87bc7996c"
COMPARISON_PATH = "docs/studies/fw-integration/m7/workflow/b06/shape-comparison.json"
REVISIONS = ("b06", "b06m7")
RESULT_HASHES = {
    "b06": "021584e964a94fb4894b0918b7d352825eb60159c6070d71dff73ff7567ac552",
    "b06m7": "d6c9eeca6b94b9ddfa734f6ba1f182fece1aed6a045919c8db8253b43a9eb5fa",
}
CLIENT_ARCHIVES = {
    "b06": ("520b0b207083d9a58d11a3d367a76e414faa0ad7",
            "5462ba8f03e6afc0deb65c2a5bc0bc22f36b943b107d675b3871816d8b2dcb0c"),
    "b06m7": ("7c749c45889b8b9ba6078636abdf5b85cf735f79",
              "32660482718064b74a6629e8f24f686f3dfb45cbdd55a19719afa42a3a500af8"),
}
CASES = tuple(
    f"warm-expected.cruise.pack_{placement}.{mode}"
    for placement in ("forward", "aft")
    for mode in ("off", "level")
)
DIGEST = re.compile(r"[0-9a-f]{64}\Z")
PART = re.compile(r"part-\d{4}\.zip\Z")
STRIP_FILES = ("airplane.avl", "commands.txt", "totals.txt", "strips.txt", "body.txt", "cpoml.dat")
GEOMETRY_TOL_M = 1e-7
LIFT_TOL_N = 1e-8
FRACTION_TOL = 1e-8


def git_blob(revision, path):
    return check_output(["git", "show", f"{revision}:{path}"], cwd=ROOT)


def verified(payload, expected, label):
    require(DIGEST.fullmatch(expected) and sha256(payload).hexdigest() == expected, f"{label} binding differs")
    return payload


class Archive:
    """Read only selected files. One compressed ZIP part is live at a time."""

    def __init__(self, revision, location, manifest_sha256):
        self.revision = revision
        self.location = location
        raw = git_blob(revision, f"{location}/manifest.json")
        self.index = json.loads(verified(raw, manifest_sha256, "public archive manifest"))
        require(self.index["schema"] == "fw-m7-public-archive-v1", "unsupported public archive schema")
        self.runs = {}
        for revision, digest in RESULT_HASHES.items():
            matches = [row for row in self.index["runs"] if row["revision"] == revision
                       and row["result_sha256"] == digest and row["parent"] is None]
            require(len(matches) == 1, f"archive is missing the unique published {revision} shape arm")
            self.runs[revision] = matches[0]
        self.parts_read = set()

    def read_many(self, paths):
        descriptors = {path: self.index["files"][path] for path in set(paths)}
        chunks_by_part = defaultdict(set)
        for item in descriptors.values():
            require(type(item["length"]) is int and 0 < item["length"] <= 32 * 1024**2,
                    "selected object exceeds file read bound")
            for digest in item["chunks"]:
                chunk = self.index["chunks"][digest]
                require(DIGEST.fullmatch(digest) and PART.fullmatch(chunk["part"])
                        and type(chunk["length"]) is int and 0 < chunk["length"] <= 8 * 1024**2,
                        "invalid archive chunk address")
                chunks_by_part[chunk["part"]].add(digest)
        chunks = {}
        for part, keys in sorted(chunks_by_part.items()):
            info = self.index["parts"][part]
            require(type(info["length"]) is int and 0 < info["length"] <= 64 * 1024**2,
                    "compressed archive part exceeds read bound")
            payload = git_blob(self.revision, f"{self.location}/{part}")
            require(len(payload) == info["length"], "compressed archive part length differs")
            with ZipFile(BytesIO(verified(payload, info["sha256"], part))) as data:
                require(len(set(data.namelist())) == len(data.namelist()), "duplicate archive member")
                for digest in keys:
                    require(data.getinfo(digest).file_size == self.index["chunks"][digest]["length"],
                            "archive chunk length differs")
                    chunks[digest] = verified(data.read(digest), digest, "archive chunk")
            self.parts_read.add(part)
            del payload
        output = {}
        for path, item in descriptors.items():
            payload = b"".join(chunks[digest] for digest in item["chunks"])
            require(len(payload) == item["length"], "assembled archive file length differs")
            output[path] = verified(payload, item["sha256"], "assembled archive file")
        return output


@dataclass(frozen=True)
class Strip:
    identity: int
    left_m: float
    right_m: float
    lift_n: float


def main_joint(export):
    """Read the wing/fin join from the authenticated sampled geometry."""
    candidate = json.loads(export["candidate.json"])
    sections = json.loads(export["sections.json"])
    main = sections[candidate["wing_key"]]
    tip = candidate["tip_fin"]
    fin = sections[tip["sections_key"]]
    point = tip["joint_plane_right"]["point_mm"]
    require(main and fin and len(point) == 3, "missing main-wing/fin boundary")
    # WingBuilder CAD negative X is physical starboard, so the absolute
    # projected CAD X station is the positive span station in AVL axes.
    joint = abs(point[0]) / 1000
    close(main[-1][0] / 1000, joint, "main-wing fin-joint station", GEOMETRY_TOL_M)
    close(abs(main[-1][1]["le_mm"][0]) / 1000, joint, "sampled main-wing leading edge", GEOMETRY_TOL_M)
    vector(fin[0][1]["le_mm"], main[-1][1]["le_mm"], "sampled shared fin-joint leading edge", 2e-5)
    require(joint > 0, "nonpositive main-wing semispan")
    return joint


def project_native(artifacts, density, speed):
    """Rebuild signed lift per strip from the original native body coefficients."""
    pressure = density * speed**2 / 2
    require(isfinite(pressure) and pressure > 0, "invalid case dynamic pressure")
    totals = assignments(artifacts["totals.txt"])
    close(totals["Beta"], 0., "unsupported sideslip", 1e-5)
    sin_alpha = sin(radians(totals["Alpha"]))
    cos_alpha = cos(radians(totals["Alpha"]))
    body = table(artifacts["body.txt"], 16)
    projected = {}
    for (name, panels, rows), (grid_name, grid_panels, edges) in zip(
        _surface_tables(artifacts["strips.txt"]), _leading_edges(artifacts["cpoml.dat"]), strict=True
    ):
        require(name == grid_name and panels == grid_panels and len(edges) == len(rows) + 1,
                "native topology does not match its strip table")
        require(name in ("wing right", "wing left"), "unexpected joined-wing native surface")
        first = next(iter(rows.values()))
        if any(abs(a - b) > 2e-5 for a, b in zip(first[:3], midpoint(*edges[:2]), strict=True)):
            edges.reverse()
        for (index, row), start, end in zip(rows.items(), edges[:-1], edges[1:], strict=True):
            require(index in body and index not in projected, "missing or duplicate native strip identity")
            vector(row[:3], midpoint(start, end), "raw strip centre", 2e-5)
            left, right = sorted((start[1], end[1]))
            signed_lift = pressure * row[4] * (sin_alpha * body[index][7] - cos_alpha * body[index][9])
            require(isfinite(signed_lift) and left < right, "invalid projected native strip")
            projected[index] = Strip(index, left, right, signed_lift)
    require(projected.keys() == body.keys(), "native projection omits body-force strips")
    return tuple(projected.values())


def verify_partition(strips, left, right):
    """Reject a compensating overlap/gap even if aggregate width still agrees."""
    ends = left
    for strip in sorted(strips, key=lambda row: row.left_m):
        if strip.right_m <= left or strip.left_m >= right:
            continue
        lo, hi = max(left, strip.left_m), min(right, strip.right_m)
        close(lo, ends, "projected strip coverage gap or overlap", GEOMETRY_TOL_M)
        ends = hi
    close(ends, right, "projected strip coverage is incomplete", GEOMETRY_TOL_M)


def main_strips(strips, semispan):
    require(len({strip.identity for strip in strips}) == len(strips), "duplicate strip identity")
    main = []
    for strip in strips:
        require(all(map(isfinite, (strip.left_m, strip.right_m, strip.lift_n)))
                and strip.left_m < strip.right_m, "invalid projected strip")
        lo, hi = strip.left_m, strip.right_m
        if lo >= semispan - GEOMETRY_TOL_M or hi <= -semispan + GEOMETRY_TOL_M:
            continue
        require(lo >= -semispan - GEOMETRY_TOL_M and hi <= semispan + GEOMETRY_TOL_M,
                "strip crosses the independently bound wing/fin joint")
        main.append(strip)
    verify_partition(main, -semispan, semispan)
    return main


def integrate(strips, semispan, shared):
    """Integrate signed aerodynamic lift assuming a constant load per strip width."""
    require(isfinite(semispan) and isfinite(shared) and 0 < shared <= semispan,
            "invalid common main-wing region")
    inner = 0.6 * shared
    main = main_strips(strips, semispan)
    verify_partition(main, -shared, shared)

    def overlap(strip, lo, hi):
        return max(0., min(hi, strip.right_m) - max(lo, strip.left_m))

    wing_terms, outer_terms = [], []
    for strip in main:
        rate = strip.lift_n / (strip.right_m - strip.left_m)
        wing_terms.append(rate * overlap(strip, -shared, shared))
        outer_terms.append(rate * (overlap(strip, -shared, -inner) + overlap(strip, inner, shared)))
    total, outer = fsum(wing_terms), fsum(outer_terms)
    require(total > 1e-4, "shared region has no meaningful positive lift")
    return dict(wing_region_lift_n=total, outer_region_lift_n=outer, outer_fraction=outer / total)


def select_run(run, revision, indexed):
    require(run["schema"] == "fw-routine-result-v1" and run["status"] == "completed"
            and run["revision"] == revision and run["run_id"] == indexed["run_id"]
            and run["configuration"]["id"] == "stock-direct-v1", "wrong saved direct-run identity")


def bound_case(run, identity, selected, dense):
    compact = run["mission_result"]["records"][identity]
    case, = [row for row in run["cases"] if row["case_id"] == identity]
    state = dense["state"]
    mode = identity.rsplit(".", 1)[1]
    placement = identity.split(".")[2]
    condition = compact["condition"]
    require(dense["id"] == compact["id"] == identity and dense["condition"] == case["condition"] == condition
            and dense["observation_hashes"] == compact["observation_hashes"]
            and dense["phase"] == compact["phase"] == case["category"] == "cruise"
            and dense["mode"] == compact["mode"] == case["mode"] == mode
            and all(row["execution"] == "dispatched" and not row.get("shared_from") for row in (dense, compact)),
            "unbound or substituted cruise case")
    require(condition["day"] == "warm" and condition["mass_case"] == "expected"
            and condition["placement"] == placement and condition["speed_m_s"] == 12,
            "unexpected matched cruise operating condition")
    require(state["state_id"] == compact["state"]["state_id"] == selected["state_id"]
            and state["status"] == compact["state"]["status"] == "supported"
            and state["loads"] == selected["loads"] and state["condition"] == selected["condition"],
            "unbound or unsupported selected native observation")
    require(compact["state"]["loads"] == {key: value for key, value in state["loads"].items() if key != "strips"},
            "compact native loads differ from the selected dense loads")
    for field in ("alpha_deg", "elevator_deg", "aileron_deg", "lift_n", "thrust_n"):
        close(selected[field], state[field], f"selected attempt {field}")
        close(state[field], compact["state"][field], f"saved observation {field}")
    coverage = state["profile"]["coverage"]
    require(coverage["complete"] and coverage["supported_strips"] == coverage["total_strips"]
            == len(state["loads"]["strips"]), "incomplete selected strip/profile support")
    return compact


def object_path(run, run_path, key, manifest):
    name = f"objects/{key}"
    path = f"{run_path}/{name}"
    require(isinstance(key, str) and DIGEST.fullmatch(key) and run["blob_index"].get(key) == name
            and manifest["files"][path]["sha256"] == key, "unbound content-addressed object")
    return path


def read_client(run):
    revision = run["revision"]
    pin, digest = CLIENT_ARCHIVES[revision]
    location = f"docs/studies/fw-integration/m7/direct/{revision}-client.tar.gz"
    raw = verified(git_blob(pin, location), digest, "public direct client archive")
    with tar_open(fileobj=BytesIO(raw), mode="r:gz") as archive:
        root = f"direct02-{revision}"
        receipt = json.load(archive.extractfile(f"{root}/receipt.json"))
        response = archive.extractfile(f"{root}/response.json").read()
        result = json.loads(verified(response, receipt["response_sha256"], "public direct client response"))
        events = [json.loads(line) for line in archive.extractfile(f"{root}/events.jsonl")]
    require(receipt["is_error"] is False and result["run_id"] == run["run_id"]
            and result["plan_fingerprint"] == run["plan_fingerprint"], "direct client returned another plan")
    return result, events


def native_attempt(run, identity, native, events, *, client_trace=False):
    state_id = run["mission_result"]["records"][identity]["state"]["state_id"]
    command = sha256(native["commands.txt"]).hexdigest()
    lattice = sha256(native["airplane.avl"]).hexdigest()
    matches = [row for row in events if row.get("case_id") == identity and row.get("method") == "avl"
               and row.get("operating_point") == state_id and row.get("command_sha256") == command
               and row.get("lattice_sha256") == lattice]
    starts = [row for row in matches if row["event"] == "native_started"]
    finishes = [row for row in matches if row["event"] == "native_finished"]
    require(len(starts) == len(finishes) == 1 and finishes[0]["status"] == "returned"
            and finishes[0]["point_returned"] is True and finishes[0]["returncode"] == 0,
            "strip artifacts do not bind to a unique returned native attempt")
    for field in ("attempt_id", "work_id", "pid", "worker_pid", "start_ticks"):
        require(starts[0][field] == finishes[0][field] is not None, "native process identity changed on return")
    accounted = [row for row in events if row.get("case_id") == identity and row["event"] == "case_accounted"]
    require(len(accounted) == 1 and accounted[0]["execution"] == "dispatched"
            and accounted[0]["status"] == "supported", "selected case lacks unique supported accounting")
    clock = "sequence" if client_trace else "at"
    require(0 < starts[0][clock] < finishes[0][clock] < accounted[0][clock], "native case event order differs")
    attempt = finishes[0]["attempt_id"]
    if client_trace:
        require(attempt in accounted[0]["source_ids"], "client case accounting excludes the selected native attempt")
    return attempt


def read_run(run, indexed, archive):
    name = indexed["path"]
    snapshot = run["bindings"]["snapshot_hashes"]
    design = f"designs/{run['design_folder']}"
    geometry = {key: f"{design}/geometry/{run['revision']}/{key}" for key in FILES}
    workbook_name = f"{design}/workbook.xlsx"
    catalog_keys = sorted(key for key in snapshot if key.startswith("catalog/"))
    names = {f"{name}/inputs/{key}" for key in [*geometry.values(), workbook_name, *catalog_keys]}
    scheduler_name = f"{name}/scheduler.json"
    names.add(scheduler_name)
    paths = {}
    for identity in CASES:
        state_id = run["mission_result"]["records"][identity]["state"]["state_id"]
        evidence = run["evidence_index"][identity]
        attempt = evidence["attempts"][str(state_id)]

        def addressed(key):
            return object_path(run, name, key, archive.index)

        case_path = addressed(evidence["case"])
        selected_path = addressed(attempt["state"])
        files = {key: addressed(attempt["native"][key]) for key in STRIP_FILES}
        paths[identity] = case_path, selected_path, files
        names.update((case_path, selected_path, *files.values()))
    payloads = archive.read_many(names)

    def input_bytes(key):
        return verified(payloads[f"{name}/inputs/{key}"], snapshot[key], "bound input snapshot")

    export = {key: input_bytes(value) for key, value in geometry.items()}
    workbook = input_bytes(workbook_name)
    catalog = {key.removeprefix("catalog/"): input_bytes(key) for key in catalog_keys}
    model = reconstruct_model(export, workbook, catalog)
    joint = main_joint(export)
    scheduler = json.loads(verified(payloads[scheduler_name], run["scheduler_evidence"]["sha256"],
                                    "saved scheduler"))
    client, client_events = read_client(run)
    rows = {}
    for identity, (case_path, selected_path, files) in paths.items():
        dense = json.loads(payloads[case_path])
        selected = json.loads(payloads[selected_path])
        compact = bound_case(run, identity, selected, dense)
        require(compact == client["mission_result"]["records"][identity], "direct client returned another cruise state")
        condition = compact["condition"]
        installed = model.evaluate(condition["placement"])
        vector(condition["cg_xyz_m"], installed["cg_xyz_m"], "independent installed CG")
        close(condition["mass_kg"], installed["mass_kg"], "independent installed mass")
        native = {key: payloads[value] for key, value in files.items()}
        scheduler_attempt = native_attempt(run, identity, native, scheduler["events"]["native_and_observations"])
        client_attempt = native_attempt(run, identity, native, client_events, client_trace=True)
        require(scheduler_attempt == client_attempt, "client and scheduler returned different native attempts")
        deck = build_deck(export, workbook, catalog, reference_xyz_m=condition["cg_xyz_m"], fins=True)
        density, speed = condition["atmosphere"]["density_kg_m3"], condition["speed_m_s"]
        capture = check_native_capture(native, selected["loads"], deck.dimensions, condition["cg_xyz_m"],
                                       density=density, speed=speed)
        strips = project_native(native, density, speed)
        close(fsum(strip.lift_n for strip in strips), capture["lift_n"], "original full-wing lift integral",
              LIFT_TOL_N)
        rows[identity] = condition, strips
    return joint, rows


def reported_regions(published):
    proposal = published["proposal_evidence"]
    regions = {}
    for entry in proposal["regional_loading"]:
        first, second = entry["case_ids"]
        require(first == second and first in CASES and first not in regions, "published cruise roles mispaired")
        regions[first] = entry
    require(regions.keys() == set(CASES), "missing paired public regional observation")
    return proposal, regions


def audit(archive, published):
    stored = archive.read_many(f"{row['path']}/result.json" for row in archive.runs.values())
    inputs = []
    for revision in REVISIONS:
        record = archive.runs[revision]
        raw = stored[f"{record['path']}/result.json"]
        run = json.loads(verified(raw, RESULT_HASHES[revision], "saved result index"))
        select_run(run, revision, record)
        paired = published["shape"]["first" if revision == "b06" else "second"]
        require(run["run_id"] == paired["label"] and paired["digest"] == RESULT_HASHES[revision],
                "comparison is tied to a different public source")
        inputs.append(read_run(run, record, archive))
    shared = min(joint for joint, _ in inputs)
    proposal, regions = reported_regions(published)
    close(proposal["common_wing_half_span_m"], shared, "published common wing region", GEOMETRY_TOL_M)
    close(proposal["outer_start_y_m"], 0.6 * shared, "published common outer boundary", GEOMETRY_TOL_M)
    rows = {}
    for identity in CASES:
        pair = [by_case[identity] for _, by_case in inputs]
        for key in ("placement", "speed_m_s", "mass_case", "day", "atmosphere", "battery_x_m"):
            require(pair[0][0][key] == pair[1][0][key], f"{identity}: incompatible matched operating inputs")
        regions_native = [integrate(strips, joint, shared)
                          for (joint, _), (_, strips) in zip(inputs, pair, strict=True)]
        reported = regions[identity]
        for derived, saved in zip(regions_native, reported["region"], strict=True):
            require(saved["case_id"] == identity and saved["evidence_id"] == f"{identity}:native-strips"
                    and saved["status"] == "integrated", "published strip source differs")
            for key, value in derived.items():
                close(value, saved[key], f"{identity} {key}",
                      FRACTION_TOL if key == "outer_fraction" else LIFT_TOL_N)
        delta = regions_native[1]["outer_fraction"] - regions_native[0]["outer_fraction"]
        close(delta, reported["outer_fraction_delta"], f"{identity} paired outer share", FRACTION_TOL)
        rows[identity] = dict(base=regions_native[0], edit=regions_native[1], change_percentage_points=100 * delta)
    return dict(common_semispan_m=shared, outer_boundary_m=0.6 * shared, pairs=rows,
                archive_parts_checked=sorted(archive.parts_read))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--archive-revision", default=ARCHIVE_REVISION)
    parser.add_argument("--archive-path", default=ARCHIVE_PATH)
    parser.add_argument("--manifest-sha256", default=MANIFEST_SHA256)
    args = parser.parse_args()
    archive = Archive(args.archive_revision, args.archive_path, args.manifest_sha256)
    published = json.loads(verified(git_blob(COMPARISON, COMPARISON_PATH), COMPARISON_SHA256,
                                    "public shapes comparison"))
    print(json.dumps(audit(archive, published), indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
