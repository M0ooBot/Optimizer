"""Replay pinned public B06 cutoff receipts in memory without a solver."""

from collections import Counter
from copy import deepcopy
import gzip
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[5]))
from tools.fw_m8.contract import audit_exchange, audit_public_example
from tools.fw_m8.binding import _fresh_roster, _git, public_inputs
from tools.fw_m8.mass import compare_mission, reconstruct_model
from tools.fw_m8.physics import check_native_capture, moment_at, vector


CUTOFF = "b5211a82d59a41eccbc2cb39c80e28e795bba7f5:docs/studies/fw-integration/m7/workflow/cutoff/archive/"
PREVIEW = "a49bd9f1eb890b1a30881c4e9dd8e9421eb05a23:docs/studies/fw-integration/m7/workflow/"
CLIENT = "942c9bfbc16318fd45f870ec4e8e48169d8bacaf:docs/studies/fw-integration/m7/workflow/cutoff/client.tar.gz"
OPERATIONS = {
    "stock AVL direct trim": "off",
    "stock AVL direct trim + NeuralFoil + installed propulsion": "powered",
    "stock AVL direct signed roll": "off",
    "flow5 thick panel comparison": "flow5",
    "bare neutral VSM": "vsm",
}
DIAGNOSTICS = {"geometry", "low-speed.vsm", "flow5.cruise", "flow5.climb"}


def require(condition, label):
    if not condition:
        raise ValueError(label)


def blob(path):
    return _git("cat-file", "blob", path)


def digest(raw):
    return sha256(raw).hexdigest()


def index(rows):
    by_id = {row["case_id"]: row for row in rows}
    require(len(by_id) == len(rows), "duplicate case ID")
    return by_id


def client_audit():
    capture = blob(CLIENT)
    require(digest(capture) == "e891253550b8bda27745e52ea6f2718bb078a0dd831203e01edd184d6f50eedd", "client capture hash")
    with tarfile.open(fileobj=BytesIO(capture)) as tar:
        def raw(path):
            return tar.extractfile(path).read()

        preview_path = "direct-ee043e14/preview-b06"
        cutoff_path = "cutoff01"
        for prefix in (preview_path, cutoff_path):
            receipt = json.loads(raw(f"{prefix}/receipt.json"))
            for key in ("request", "response"):
                require(digest(raw(f"{prefix}/{key}.json")) == receipt[f"{key}_sha256"], f"{prefix} client {key} hash")
        preview = json.loads(raw(f"{preview_path}/response.json"))
        response = json.loads(raw(f"{cutoff_path}/response.json"))
        request = json.loads(raw(f"{cutoff_path}/request.json"))
        wire = raw(f"{cutoff_path}/events.jsonl")
    require(digest(wire) == "152c2727dc12816c90b21fcca9262578469058c2dce2d1b04bbe9a67206f31f7", "cutoff event stream hash")
    require(request == json.loads(blob(PREVIEW + "requests/b06-cutoff.json"))
            and request["arguments"]["time_limit_s"] == 90, "client request differs from published cutoff declaration")
    events = [json.loads(line) for line in wire.splitlines()]
    require(events[-1]["status"] == "partial" and all(row.get("milestone") != "complete_cg" for row in events),
            "unexpected complete result")
    source = {row["attempt_id"]: row for row in events if row["event"] == "native_started"}
    observed = [(row["work_id"], row["command_sha256"], row["lattice_sha256"]) for row in source.values()]
    require(len(set(observed)) == len(observed), "duplicate exact command/lattice work in a case")
    # The frozen M8 checker consumes the CONTRACT example vocabulary. Preserve the
    # published events and project this release's explicit method and native identity.
    adapted_preview, adapted_response, adapted_events = deepcopy((preview, response, events))
    for envelope in (adapted_preview, adapted_response):
        for row in envelope["cases"]:
            row["operation"] = OPERATIONS.get(row["operation"], row["operation"])
    for row in adapted_events:
        if row["event"] in {"native_started", "native_finished"}:
            start = source[row["attempt_id"]]
            require(row["method"] == "avl" and row["work_id"] == start["work_id"] == row["case_id"],
                    "unexpected B06 wire method or case work identity")
            for field in ("command_sha256", "lattice_sha256"):
                if field in row:
                    require(row[field] == start[field], "wire native hash changed")
            row["method"] = "AVL"
            row["work_id"] = "/".join(start[key] for key in ("work_id", "command_sha256", "lattice_sha256"))
    return preview, response, events, audit_exchange(adapted_preview, adapted_events, adapted_response)


def replay():
    manifest_data = blob(CUTOFF + "manifest.json")
    require(digest(manifest_data) == "920d13d8275d45e7cebd498555de3ef300911b52bbfd03b9ca5fe512b0f28667", "archive manifest hash")
    manifest = json.loads(manifest_data)
    data = blob(CUTOFF + "part-0000.zip")
    require(digest(data) == "0b98ddf8ef4bf6e6af37ee368699dfa8600d65ff23be1cdba016154600f49f9f", "archive part hash")
    with ZipFile(BytesIO(data)) as archive:
        def read(path):
            entry = manifest["files"][path]
            chunks = []
            for sha in entry["chunks"]:
                raw = archive.read(sha)
                require(digest(raw) == sha and len(raw) == manifest["chunks"][sha]["length"], "archive chunk integrity")
                chunks.append(raw)
            content = b"".join(chunks)
            require(len(content) == entry["length"] and digest(content) == entry["sha256"], "archive file integrity")
            return content

        path, = [name for name in manifest["files"] if name.endswith("/result.json")]
        root = path.rsplit("/", 1)[0]
        result = json.loads(read(path))
        saved = result["scheduler_evidence"]
        telemetry_bytes = read(f"{root}/{saved['file']}")
        require(digest(telemetry_bytes) == saved["sha256"], "scheduler receipt binding")
        telemetry = json.loads(telemetry_bytes)
        raw_results = {}
        for mode in ("off", "level"):
            name = f"warm-expected.cruise.pack_forward.{mode}"
            row = result["mission_result"]["records"][name]
            item = result["evidence_index"][name]["attempts"][str(row["state"]["state_id"])]
            def object_bytes(sha):
                raw = read(f"{root}/{result['blob_index'][sha]}")
                require(digest(raw) == sha, "retained evidence object hash")
                return raw
            state = json.loads(object_bytes(item["state"]))
            artifacts = {name: object_bytes(item["native"][name]) for name in (
                "totals.txt", "body.txt", "strips.txt", "cpoml.dat", "commands.txt", "airplane.avl",
            )}
            raw_results[name] = state, artifacts

    preview, wire_result, wire_events, contract = client_audit()
    require(preview == json.loads(gzip.decompress(blob(PREVIEW + "previews/b06.json.gz"))), "public preview copies differ")
    require(all(wire_result[field] == result[field] for field in ("cases", "status", "plan_fingerprint_input", "work")),
            "wire response and stored result disagree")
    declaration = json.loads(blob(PREVIEW + "requests/b06-cutoff.json"))["arguments"]["mission_declaration"]
    source = public_inputs("b06")
    mass = reconstruct_model(source.geometry, source.workbook, source.catalog)
    intent = yaml.safe_load(source.members[f"{source.design}/intent.yaml"])
    expected_input, rows, _, clearance = _fresh_roster(source, mass, dict(declaration, static=True), intent)
    installed_mass = compare_mission(mass, result["mission"])
    require(result["mission"]["source_hashes"] == expected_input["source_hashes"], "cutoff input provenance differs")
    expected = {row.case_id: row for row in rows}
    planned, published = index(preview["cases"]), index(result["cases"])
    require(planned.keys() == published.keys() == (expected.keys() | DIAGNOSTICS), "independent roster inventory differs")
    for label, envelope in (("normal preview", preview), ("cutoff receipt", result)):
        preimage = envelope["plan_fingerprint_input"]
        canonical = json.dumps(preimage, sort_keys=True, allow_nan=False).encode()
        require(digest(canonical) == envelope["plan_fingerprint"], f"{label} plan preimage")
        require(preimage["work_bounds"] == (envelope["work_bounds"] if label == "normal preview" else envelope["work"]["bounds"]),
                f"{label} work-bound preimage")
    require(preview["plan_fingerprint_input"] == result["plan_fingerprint_input"]
            and preview["plan_fingerprint"] == result["plan_fingerprint"], "cutoff and normal preview bound plans differ")
    for key, row in expected.items():
        reference = planned[key]
        actual = published[key]
        condition = actual["condition"]
        for field in ("case_id", "category", "operation", "condition", "depends_on", "max_native_invocations"):
            require(reference[field] == actual[field], f"{key} normal-preview structure differs in {field}")
        require(actual["category"] == row.phase and condition["placement"] == row.placement_id
                and condition["speed_m_s"] == row.speed_m_s
                and condition["power_mode"] == ("off" if row.parent_id else row.mode),
                f"{key} case binding differs from independent inputs")
        if row.phase == "roll":
            require(condition["parent_power_mode"] == expected[row.parent_id].mode
                    and condition["signed_helix_target"] == row.helix_target and condition["pitch_offset_deg"] == row.pitch_offset_deg,
                    f"{key} signed setting differs")
        require(bool(row.gap) == (actual["reason_code"] == "declared_case_gap"), f"{key} expected omission differs")
    support = Counter(row["support"] for row in published.values())
    omitted = {key for key, row in published.items() if row["support"] == "missing"}
    require(omitted == result["omissions"].keys() == set(result["mission_result"]["omitted"]), "cutoff omissions disagree")
    require(result["status"] == "partial", "cutoff result claimed completion")
    require(result["geometry"]["installation"]["W9"] == "open"
            and result["geometry"]["installation"]["cutout"]["required_disc_clearance_mm"] == clearance, "W9 gate")

    events = telemetry["events"]["native_and_observations"]
    event_count = Counter(row["event"] for row in events)
    keyed = {
        tag: {row["attempt_id"]: row for row in events if row["event"] == tag}
        for tag in ("native_started", "native_finished")
    }
    for tag, portable in keyed.items():
        client = {row["attempt_id"]: row for row in wire_events if row["event"] == tag}
        require(client.keys() == portable.keys(), f"client and portable {tag} inventories differ")
        for attempt, row in portable.items():
            require(all(row[field] == client[attempt][field] for field in (
                "case_id", "work_id", "pid", "method", "status", "point_returned", "command_sha256", "lattice_sha256",
            ) if field in row or field in client[attempt]), f"client and portable {tag} binding differs")
    starts, finishes = keyed.values()
    require(starts.keys() == finishes.keys() and all(len(keyed[tag]) == event_count[tag] for tag in keyed), "attempt inventory")
    for attempt, start in starts.items():
        finish = finishes[attempt]
        require(all(start[key] == finish[key] for key in ("pid", "work_id", "method", "case_id"))
                and start["method"] == "avl" and finish["at"] >= start["at"], "attempt binding or cleanup ordering")
        require(start["case_id"] in expected and not expected[start["case_id"]].gap, "attempt outside declared roster")
    for row in published.values():
        for attempt in row["source_ids"]:
            finish = finishes[attempt]
            require(finish["case_id"] == row["case_id"] and finish["point_returned"], "unbound published native source")
    actual = result["work"]["actual"]
    returned = sum(row["point_returned"] for row in finishes.values())
    require((len(starts), len(finishes), len(starts), returned) == tuple(
        actual[key] for key in ("native_processes_started", "native_processes_reaped",
                                "native_operating_points_attempted", "native_operating_points_completed")
    ), "native counters differ from saved process events")
    require("complete_cg" not in telemetry["observations"], "cutoff claimed complete CG")

    strip_checks = {}
    reference = expected_input["reference"]
    dimensions = tuple(reference[name] for name in ("area_m2", "chord_m", "span_m"))
    for key, (state, artifacts) in raw_results.items():
        row = expected[key]
        properties = mass.evaluate(row.placement_id)
        pressure = result["mission"]["primary"]["atmosphere"]["density_kg_m3"]
        audited = check_native_capture(artifacts, state["loads"], dimensions, properties["cg_xyz_m"],
                                       density=pressure, speed=row.speed_m_s)
        require(sum(
            attempt["case_id"] == key and attempt["command_sha256"] == digest(artifacts["commands.txt"])
            and attempt["lattice_sha256"] == digest(artifacts["airplane.avl"])
            and finishes[attempt_id]["point_returned"]
            for attempt_id, attempt in starts.items()
        ) == 1, f"{key} raw command and lattice do not identify one returned process")
        prop = state["installed_propulsion"]
        installation = expected_input["installation"]
        axis = installation["thrust_axis"]
        force = [a * prop["thrust_n"] * sign for a, sign in zip(axis, (-1, 1, -1), strict=True)]
        vector(force, prop["thrust_body_n"], "installed body thrust")
        vector(moment_at((0, 0, 0), force, installation["thrust_point_xyz_m"], properties["cg_xyz_m"]),
               prop["thrust_moment_body_nm"], "installed thrust moment about CG")
        require(prop["mode"] == row.mode and (prop["thrust_n"] == 0 if row.mode == "off" else prop["thrust_n"] > 0),
                "installed propulsion mode or thrust")
        require(not {"power_mode", "thrust_n"} & state["aerodynamic_input"].keys(), "propulsion leaked into aerodynamic input")
        strip_checks[key] = dict(strips=audited["strip_count"], thrust_n=prop["thrust_n"])
    native_status = Counter(row["status"] for row in finishes.values())
    require(native_status.keys() == {"returned", "cancelled"} and native_status["returned"] == returned,
            "unexpected native finish status")
    return dict(
        scope="saved partial B06 and separately timed normal preview", support=dict(support),
        expected_core=len(expected), grid_stations=len(expected_input["grid"]), mass=installed_mass,
        saved_native=dict(starts=len(starts), reaps=len(finishes), returned=returned, cancelled=native_status["cancelled"]),
        saved_scheduler_events=dict(event_count), strip_checks=strip_checks,
        wire_events=len(wire_events), contract_adapter=contract["terminal"],
        synthetic_contract=audit_public_example()["terminal"],
        null_success_reason_codes=sum(row["support"] == "direct" and "reason_code" in row and row["reason_code"] is None
                                      for row in wire_result["cases"]),
        complete_wire_trace_in_portable_archive=False, solver_dispatches=0,
    )


if __name__ == "__main__":
    print(json.dumps(replay(), indent=2, sort_keys=True))
