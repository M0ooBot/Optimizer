"""Verify the public M7 candidate and captured plans without executing its wheel."""

import base64
from collections import Counter
import csv
from dataclasses import replace
from email.parser import BytesParser
from hashlib import sha256
from io import BytesIO, StringIO
import json
from math import isfinite
from pathlib import Path, PurePosixPath
import re
import sys
import tarfile
import tomllib
from zipfile import ZipFile

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[5]))
from tools.fw_m8.binding import _close, _fresh_roster, _git, public_inputs
from tools.fw_m8.contract import COUNTERS
from tools.fw_m8.mass import FILES, compare_mission, reconstruct_model


BASE = "docs/studies/fw-integration/m7"
CANDIDATE = "3f273682a0148bfa5d7cb1e445b33dde3f928593"
SOURCE = "de3bd999c077e7c7dbba3ab9d10bd3a967fa283a"
REDUCED = "e264bbbf376f31793f61b7fb995d38c1d47ecfdc"
ENGINE = "fw-successor-routine-v1"
D, R = "stock-direct-v1", "stock-reduced-v1"
WHEEL = "planeopt-0.1.0-py3-none-any.whl"
DIST = "planeopt-0.1.0.dist-info"
WHEEL_HASH = "07b3c5265e29604fbbe16bacc003808d93f1b6120f8dc3fb291c9bff4f85bfb5"
MODEL_HASH = "1bfe21780f626837606f393437315a5c46cfd68c5d70b26fd3d4be2b3668f6ce"
PREVIEW_HASH = "159307ff0d25b3fff3587ab2845522d4a286467517c69591300b6f9d233095a6"
REDUCED_ZIP = "5e8d53f760757e8fba08b0832a5abcd0fcca8e96fb1fad2f7f7dda2cc14370ee"
REDUCED_MANIFEST = "4ea7ea56a6b443b683a6cc4fe300f055397a273044ad772586f71a2797d1e149"
SCHEMAS = {
    "schema-v1.json": "f2006e13ab9bb5fc382c8ba0aef848cf772f1c34bfe20a01c6a332ec003b5099",
    "experimental-v1.json": "29aefea3e05ccdc9b0adc31e1c0c65b1aac064c4e19f7d551f3a5159837060e9",
}
CONFIGS = {
    D: "e62d6d94ef330a172f78012d244aecdca7413bc2ee2dbf6f29798711d1e3206c",
    R: "683753ce83ac707cb756831db9aa2e2c6d5b2512bc5c37fd24bcd5f63dd3fec2",
}
PLANS = {
    ("b19", D): "4207a0c04bf336a9b07c06548d7c0ef45412073abe62295353622e43137346ea",
    ("b06", D): "31b685aafd41e9a68ad3752a9b8b6a26cae7defdfc1a6179cc7cfd0009f83da4",
    ("b06m7", D): "37f887e9bf9731fee0c56980b3b59ce090ea767dca8041161c8cdb11a1fa7ec2",
    ("b19", R): "f5d76390694fafc0df1843c753b29ea242ee0af5311128f21863b7012ea8e925",
}
PRIOR = {
    "b19": ("27ca95cee0d2f8f5aef95abc481d0092e4b7850f",
            "cc1e41905c3603c5c20b7355802ed2e35a076f97d467f57df2f03d53d5b89837",
            "direct-ee043e14/preview-b19", "direct01-b19"),
    "b06": ("520b0b207083d9a58d11a3d367a76e414faa0ad7",
            "5462ba8f03e6afc0deb65c2a5bc0bc22f36b943b107d675b3871816d8b2dcb0c",
            "preview02-b06", "direct02-b06"),
    "b06m7": ("7c749c45889b8b9ba6078636abdf5b85cf735f79",
              "32660482718064b74a6629e8f24f686f3dfb45cbdd55a19719afa42a3a500af8",
              "preview02-b06m7", "direct02-b06m7"),
}
RESOURCES = dict(workers=5, cpu_slots=8, memory_mib=12288, worker_memory_mib=11904,
                 coordinator_memory_mib=384, math_threads_per_worker=1)
AVL = "fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a"
VSM = ("a2a91cb02c05cef4c0201dfe2a666eba8e941f0f", "4f5203a6d8474d185fffd950db5a25fcb2e95caf696318142b2b8e937e6b441a")
FLOW_WORKER = "81baaa552947b28ef28917190967eff3c4000c7bddc31f5939ef8ff15765af75"
FLOW_LIBS = {
    "libflow5-io-lib.so.1": "662e3509f0fd28200a15bf4c09b2316e2b045d63270c9cca72d4d8c23bca3b58",
    "libflow5-lib.so.1": "3d65efa4be4b4830cb6bd8df85d22e4d69a73ef2b7bf1e8d6bba64b5e0e8c5e0",
    "libXFoil.so.1": "42904e5b307dfffc5c5f7f3204bf3f5825a91f9995d47ce144eabb08fb5660dc",
}
PROFILE_HASH = "e87ac5779e4b8a020264cad90efa0918477542bbfb7ab6f8226d66107c2d4aa4"
PROFILE_FILES = {
    "__init__.py": "62ef2fee1386cf6318ff72ad55602afff1dff134eb415e1f468641879fbb3dc7",
    "main.py": "e467c7f631ec35730afe55450fb403a988614eeb7b00c5402d852029437780da",
    "nn_weights_and_biases/scaled_input_distribution.npz": "63a33149c902ad01ecf537dd2d127d9e7ffbf86527893f4dc76f25f7087a3573",
    "nn_weights_and_biases/nn-large.npz": "5887776003b3964db4615867565b33a68db3304e2cb4350f60372c2068a91c52",
    "nn_weights_and_biases/nn-medium.npz": "6cae229ce9ab9df0c3c68a1a441fae529a78481409d6b3ac4baf17ee58715952",
}
EXPERIMENT = {
    "configuration": R, "reductions": ["powered", "roll"],
    "powered": dict(method="bounded-local-powered-v1", direct_points=3, electrical_lookups=4,
                    local_iterations_per_solve=8, total_local_iterations=72),
    "roll": dict(method="signed-parent-selection-v1", command_band_deg=0.25, direct_points_per_setting=9,
                 selection_scope=["speed", "sign", "pitch setting"]),
}
DIRECT_POLICY = dict(configuration=D, scheduler="opening-breadth-v1", attempt_policy="fresh-stock-avl-per-point",
                     avl_chordwise_panels=12, lifting_line=False, reductions=[], math_threads_per_worker=1,
                     default_workers=5, ceiling_mib=12288)
FLOW_EXCLUSION = "No qualified flow5 contour translation matches the bound geometry"


def require(condition, label):
    if not condition:
        raise ValueError(label)


def digest(data):
    return sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, allow_nan=False).encode()


def verified(payload, expected, label):
    require(digest(payload) == expected, f"{label} digest differs")
    return payload


def decode(payload):
    def strict_pairs(pairs):
        data = dict(pairs)
        require(len(data) == len(pairs), "duplicate JSON property")
        return data

    def reject_constant(value):
        raise ValueError(f"invalid JSON number {value}")

    return json.loads(payload, object_pairs_hook=strict_pairs, parse_constant=reject_constant)


def blob(pin, name):
    return _git("cat-file", "blob", f"{pin}:{name}")


def tar_files(payload):
    with tarfile.open(fileobj=BytesIO(payload), mode="r:*") as archive:
        files = [member for member in archive if not member.isdir()]
        require(all(member.isfile() for member in files)
                and len({member.name for member in files}) == len(files), "invalid tar member inventory")
        return {member.name: archive.extractfile(member).read() for member in files}


def zip_files(payload):
    with ZipFile(BytesIO(payload)) as archive:
        require(len(set(archive.namelist())) == len(archive.namelist()), "duplicate ZIP member")
        return {item.filename: archive.read(item) for item in archive.infolist() if not item.is_dir()}


def model_digest(package):
    digest = sha256()
    for name, content in sorted(package.items()):
        basename = name.removeprefix("planeopt/")
        path = PurePosixPath(basename)
        if (path.parts[0] in {"gui", "report", "cli.py", "__main__.py"}
                or "__pycache__" in path.parts or path.suffix in {".pyc", ".pyo"}):
            continue
        digest.update(basename.encode() + b"\0" + content + b"\0")
    return digest.hexdigest()


def audit_wheel(files, source):
    record = f"{DIST}/RECORD"
    declared = {}
    for name, binding, size in csv.reader(StringIO(files[record].decode())):
        require(name not in declared, "duplicate wheel RECORD path")
        declared[name] = (binding, size)
    require(declared.keys() == files.keys() and declared[record] == ("", ""), "wheel RECORD inventory differs")
    for name, data in files.items():
        if name != record:
            encoded = base64.urlsafe_b64encode(sha256(data).digest()).rstrip(b"=").decode()
            require(declared[name] == (f"sha256={encoded}", str(len(data))), f"wheel RECORD differs for {name}")
    packaged = {name: data for name, data in files.items() if name.startswith("planeopt/")}
    git_files = {name.removeprefix("src/"): data for name, data in source.items() if name.startswith("src/planeopt/")}
    require(packaged.keys() == git_files.keys(), "wheel package inventory differs from Git")
    for name, data in packaged.items():
        require(data == git_files[name], f"wheel package source differs from Git for {name}")
    metadata = BytesParser().parsebytes(files[f"{DIST}/METADATA"])
    wheel = BytesParser().parsebytes(files[f"{DIST}/WHEEL"])
    project = tomllib.loads(source["pyproject.toml"].decode())["project"]
    extras = project["optional-dependencies"]
    dependencies = project["dependencies"] + [f"{spec} ; extra == '{extra}'"
                                              for extra, specs in extras.items() for spec in specs]
    entry_points = files[f"{DIST}/entry_points.txt"].decode()
    require(set(files) - packaged.keys() == {f"{DIST}/{name}" for name in
            ("RECORD", "METADATA", "WHEEL", "entry_points.txt", "licenses/LICENSE")}, "unexpected wheel metadata member")
    require(metadata["Name"] == project["name"] == "planeopt" and metadata["Version"] == project["version"] == "0.1.0"
            and metadata["Requires-Python"] == project["requires-python"]
            and wheel["Tag"] == "py3-none-any" and wheel["Root-Is-Purelib"] == "true"
            and files[f"{DIST}/licenses/LICENSE"] == source["LICENSE"],
            "wheel metadata contradicts the frozen source")
    require(Counter(metadata.get_all("Requires-Dist", [])) == Counter(dependencies)
            and Counter(metadata.get_all("Provides-Extra", [])) == Counter(extras.keys()),
            "wheel dependency metadata differs from frozen source")
    require(dict(line.split(" = ", 1) for line in entry_points.splitlines() if " = " in line) == project["scripts"],
            "wheel entry points differ from frozen source")
    computed = model_digest(packaged)
    require(computed == MODEL_HASH, "wheel model content digest differs")
    return {"record_files": len(files), "source_files": len(packaged), "model_sha256": computed}


SCHEMA_KEYWORDS = set("""
    $defs $id $ref $schema additionalProperties allOf anyOf const enum exclusiveMinimum if
    items maxItems minItems minLength minimum not oneOf pattern properties required then title type
""".split())


def scalar_json_equal(left, right):
    require(type(right) in (bool, str, int, float, type(None)), "unexpected pinned schema comparison type")
    if type(right) in (int, float):
        return type(left) in (int, float) and left == right
    return type(left) is type(right) and left == right


def schema_matches(instance, rule, catalog, document):
    """Evaluate the bounded vocabulary present in these two hash-pinned schemas."""
    if isinstance(rule, bool):
        return rule
    require(rule.keys() <= SCHEMA_KEYWORDS, "unexpected pinned schema vocabulary")

    def match(value, nested):
        return schema_matches(value, nested, catalog, document)

    if "$ref" in rule:
        name, pointer = rule["$ref"].split("#", 1)
        target = name or document
        current = catalog[target]
        for part in pointer.split("/")[1:]:
            token = part.replace("~1", "/").replace("~0", "~")
            current = current[int(token) if isinstance(current, list) else token]
        if not schema_matches(instance, current, catalog, target):
            return False
    number = type(instance) is int or type(instance) is float and isfinite(instance)
    kinds = {
        "null": instance is None, "boolean": type(instance) is bool, "object": type(instance) is dict,
        "array": type(instance) is list, "string": type(instance) is str, "number": number,
        "integer": number and (type(instance) is int or instance.is_integer()),
    }
    if wanted := rule.get("type"):
        if not any(kinds[key] for key in ([wanted] if isinstance(wanted, str) else wanted)):
            return False
    if "const" in rule and not scalar_json_equal(instance, rule["const"]):
        return False
    if "enum" in rule and not any(scalar_json_equal(instance, entry) for entry in rule["enum"]):
        return False
    for key, condition in (("allOf", all), ("anyOf", any), ("oneOf", lambda values: sum(values) == 1)):
        if key in rule and not condition(match(instance, option) for option in rule[key]):
            return False
    if "not" in rule and match(instance, rule["not"]):
        return False
    if "if" in rule and match(instance, rule["if"]) and not match(instance, rule.get("then", True)):
        return False
    if kinds["object"]:
        properties = rule.get("properties", {})
        if not set(rule.get("required", ())) <= instance.keys():
            return False
        if not all(match(value, properties.get(key, rule.get("additionalProperties", True)))
                   for key, value in instance.items()):
            return False
    if kinds["array"]:
        if not rule.get("minItems", 0) <= len(instance) <= rule.get("maxItems", float("inf")):
            return False
        if "items" in rule and not all(match(item, rule["items"]) for item in instance):
            return False
    if kinds["string"] and (len(instance) < rule.get("minLength", 0)
                            or "pattern" in rule and not re.search(rule["pattern"], instance)):
        return False
    if number and (instance < rule.get("minimum", -float("inf"))
                   or instance <= rule.get("exclusiveMinimum", -float("inf"))):
        return False
    return True


def validate(instance, catalog, configuration, kind):
    document = "schema-v1.json" if configuration == D else "experimental-v1.json"
    schema = catalog[document]
    require(schema_matches(instance, schema["$defs"][kind], catalog, document)
            and schema_matches(instance, schema, catalog, document),
            f"{configuration} {kind} violates the pinned wire schema")


def configuration_digest(configuration, profile, *, scheduler="opening-breadth-v1"):
    policy = DIRECT_POLICY | {"scheduler": scheduler}
    if configuration == R:
        policy |= EXPERIMENT | {"native_method": "avl-stock-3.52-v1"}
    return digest(canonical(dict(policy=policy, stock_avl_sha256=AVL, profile=profile,
                                 flow5=dict(worker_sha256=FLOW_WORKER, libraries=FLOW_LIBS))))


def capture(files, path):
    def read(name):
        return files[f"{path}/{name}"]

    receipt = decode(read("receipt.json"))
    require(receipt["is_error"] is False and receipt["tool"] == "screen_design", "wrong preview client receipt")
    request = decode(verified(read("request.json"), receipt["request_sha256"], "request receipt"))
    response = decode(verified(read("response.json"), receipt["response_sha256"], "response receipt"))
    events = [decode(line) for line in read("events.jsonl").splitlines()]
    return request, response, events, receipt


def indexed(rows):
    mapped = {row["case_id"]: row for row in rows}
    require(len(mapped) == len(rows), "duplicate case identity")
    return mapped


def audit_preview(exchange, schemas, revision, configuration, mission):
    request, preview, events, receipt = exchange
    for payload, kind in ((request, "request"), (preview, "preview")):
        validate(payload, schemas, configuration, kind)
    args = request["arguments"]
    method = dict(id=configuration, fingerprint=CONFIGS[configuration])
    require(args["preview"] is True and args["configuration"] == configuration and args["engine"] == ENGINE
            and args["candidate_revision"] == preview["revision"] == mission["revision"] == revision
            and args["compute"] == dict(mode="custom", cpu_limit=8, use_accelerators=False)
            and args.get("time_limit_s") is None and args.get("compare_to") is None
            and preview["configuration"] == method and preview["engine"] == ENGINE, "stock preview identity")
    require(receipt["source_roots"] == [] and receipt.get("routine_experiments", []) == ([] if configuration == D else [R]),
            "preview used unexpected source roots or optional methods")
    for event in events:
        validate(event, schemas, configuration, "event")
    require([event["event"] for event in events] == ["submitted", "plan_ready"]
            and [event["sequence"] for event in events] == [1, 2]
            and 0 <= events[0]["received_s"] <= events[1]["received_s"] <= receipt["received_s"]
            and events[0]["configuration"] == configuration and events[0]["engine"] == ENGINE
            and events[0]["counters"] == dict.fromkeys(COUNTERS, 0)
            and events[1]["counters"] == dict(dict.fromkeys(COUNTERS, 0), logical_cases_planned=len(preview["cases"]))
            and all(event.get("configuration", D) == configuration for event in events),
            "preview capture contains work or lacks a causal plan receipt")
    preimage = preview["plan_fingerprint_input"]
    require(digest(canonical(preimage)) == events[1]["plan_fingerprint"] == preview["plan_fingerprint"]
            == PLANS[revision, configuration], "plan fingerprint differs from the candidate preimage")
    require(preimage["configuration"] == method and preimage["mission_sha256"] == digest(canonical(mission))
            and preimage["cases"] == preview["cases"]
            and preimage["work_bounds"] == preview["work_bounds"] == events[1]["work_bounds"]
            and preimage["resource_policy"] == RESOURCES
            and all(preview["resources"][key] == value for key, value in RESOURCES.items())
            and 0 < preview["resources"]["max_concurrent_reserved_mib"] <= RESOURCES["worker_memory_mib"],
            "visible preview case, mission or work envelope differs from the fingerprinted plan")
    require(preview["thresholds"] == mission["quantities"] and preview["installation"] == mission["installation"]
            and preview["reference"] == mission["reference"], "visible plan changes physical mission values")
    methods = preview["methods"]
    require(methods["avl"] == "stock direct" and methods["lifting_line"] is False
            and methods["process_reuse"] is False
            and methods["approximation_switches"] == ([] if configuration == D else ["powered", "roll"]),
            "preview advertises an out-of-scope method")
    require(preview.get("policy") == (None if configuration == D else EXPERIMENT),
            "preview optional policy differs from the candidate nomination")
    return indexed(preview["cases"])


def derive_roles(revision, declaration, mission):
    source = public_inputs("b06" if revision == "b06m7" else revision)
    if revision == "b06m7":
        edit = verified(blob("2ec5d6f5888b60f55eaadbdcb139613d09432fd6", f"{BASE}/workflow/b06m7.tar.gz"),
                        "123eb8e5187c51352e7c38607005794eb867e476b49ee1f5fb1b425c55679eeb", "edited light export")
        files = tar_files(edit)
        edited = {f"{source.design}/geometry/b06m7/{name}": files[f"b06m7/{name}"] for name in FILES}
        source = replace(source, revision=revision, members=source.members | edited)
    model = reconstruct_model(source.geometry, source.workbook, source.catalog)
    intent = yaml.safe_load(source.members[f"{source.design}/intent.yaml"])
    expected, rows, _, _ = _fresh_roster(source, model, declaration | {"static": True}, intent)
    compare_mission(model, mission)
    require(mission["source_hashes"] == expected["source_hashes"] and mission["revision"] == expected["revision"],
            "plan source hashes differ from independently reconstructed input")
    return expected, {row.case_id: row for row in rows}


def audit_roles(cases, revision, mission, roles):
    diagnostics = {"geometry", "low-speed.vsm", "flow5.cruise", "flow5.climb"}
    require(cases.keys() == roles.keys() | diagnostics, "candidate preview differs from the independent physical roster")
    contexts = {row["id"]: row for row in [mission["primary"], *mission["variations"]]}
    positions = {(context["id"], place["id"]): place for context in contexts.values() for place in context["placements"]}
    for key, role in roles.items():
        case = cases[key]
        condition = case["condition"]
        context = contexts[role.context_id]
        position = positions[role.context_id, role.placement_id]
        require(case["category"] == role.phase and case["mode"] == role.mode and bool(case["gap"]) == bool(role.gap)
                and condition["speed_m_s"] == role.speed_m_s and condition["placement"] == role.placement_id
                and condition["day"] == context["atmosphere"]["day"] and condition["mass_case"] == context["mass_case"]
                and condition["power_mode"] == ("off" if role.phase == "roll" else role.mode)
                and condition["phase"] == ("launch" if role.phase == "roll" else role.phase)
                and condition["role"] == (role.role_id if role.phase in {"launch", "roll"} else role.phase),
                f"{key} changed independent physical role")
        require(all(_close(condition[field], position[field]) for field in
                    ("cg_xyz_m", "battery_xyz_m", "mass_kg", "inertia_kg_m2")), f"{key} changed physical mass placement")
        if role.phase == "roll":
            require(role.parent_id in case["depends_on"] and condition["signed_helix_target"] == role.helix_target
                    and condition["pitch_offset_deg"] == role.pitch_offset_deg
                    and condition["parent_power_mode"] == roles[role.parent_id].mode, f"{key} changed signed command")
    vsm = cases["low-speed.vsm"]
    require(not vsm.get("gap") and vsm["operation"] == "bare neutral VSM"
            and vsm["condition"]["speed_m_s"] == mission["low_speed"]["speed_m_s"] and not vsm["depends_on"],
            "candidate changed independent VSM scope")
    for phase, role, mode in (("cruise", "cruise", "level"), ("climb", "launch", "steady")):
        case = cases[f"flow5.{phase}"]
        parents = {key for key, row in roles.items() if row.phase == role and row.mode == mode
                   and row.context_id == mission["primary"]["id"]}
        require(set(case["depends_on"]) == parents and case["operation"] == "flow5 thick panel comparison"
                and case.get("gap") == (None if revision == "b19" else FLOW_EXCLUSION)
                and (case["max_native_invocations"] > 0) == (revision == "b19"), "flow5 qualification differs")
    require(cases["geometry"]["category"] == "geometry" and not cases["geometry"]["depends_on"]
            and cases["geometry"]["max_native_invocations"] == 0, "geometry preview declares unexpected native work")


def load_reduced():
    directory = f"{BASE}/workflow/b19/reduced"
    manifest = decode(verified(blob(REDUCED, f"{directory}/manifest.json"), REDUCED_MANIFEST, "reduced manifest"))
    packed = verified(blob(REDUCED, f"{directory}/b19-reduced-comparison.zip"), REDUCED_ZIP, "reduced archive")
    require(len(packed) == manifest["archive"]["length"] and manifest["archive"]["sha256"] == REDUCED_ZIP,
            "reduced archive manifest changed")
    files = zip_files(packed)
    require(files.keys() == manifest["files"].keys(), "reduced archive members differ from manifest")
    for name, entry in manifest["files"].items():
        require(len(files[name]) == entry["length"], f"reduced archive length differs for {name}")
        verified(files[name], entry["sha256"], name)
    return files, manifest


def audit_deployment(run, model):
    bindings = run["bindings"]
    method = dict(id=R, fingerprint=CONFIGS[R])
    require(bindings["engine"] == ENGINE and bindings["revision"] == "b19"
            and bindings["model_sha256"] == model == MODEL_HASH
            and bindings["configuration"] == run["configuration"] == method
            and bindings["input_hashes"] == run["input_hashes"] and bindings["experiment"] == EXPERIMENT,
            "reduced binding is outside the stock paired nomination")
    require(bindings["mission_sha256"] == digest(canonical(run["mission"]))
            and bindings["mission_declaration_sha256"] == digest(canonical(run["mission_declaration"])),
            "reduced mission or declaration fingerprint differs")
    deployment = run["solver_deployment"]
    require(deployment["host"] == "linux" and deployment["gaps"] == []
            and bindings["solver"]["method"] == "stock AVL direct"
            and deployment["avl"]["sha256"] == bindings["solver"]["executable_sha256"] == AVL,
            "saved R is not bound to the nominated stock AVL")
    flow = run["flow5"]
    flow_files = deployment["flow5"]
    require(flow["enabled"] is True and flow["worker_sha256"] == flow_files["worker"]["sha256"] == FLOW_WORKER
            and {key: row["sha256"] for key, row in flow_files["libraries"].items()} == FLOW_LIBS
            and flow["mission_identity"] == run["mission_result"]["identity"],
            "saved R flow5 diagnostic binding differs")
    records = run["mission_result"]["records"]
    require(flow["comparisons"].keys() == {"climb", "cruise"}, "saved R lost a qualified flow5 comparison")
    for phase, comparison in flow["comparisons"].items():
        source = comparison["binding"]
        key = source["case_id"]
        record = records[key]
        require(comparison["case_id"] == key and source["revision"] == run["revision"]
                and source["condition"] == record["condition"] and source["state_id"] == record["state"]["state_id"]
                and source["geometry_hashes"] == run["input_hashes"]
                and record["phase"] == ("cruise" if phase == "cruise" else "launch")
                and record["mode"] == ("level" if phase == "cruise" else "steady"),
                f"saved R flow5 {phase} direct-parent binding differs")
    internal_vsm = bindings["methods"]["vsm"]
    vsm = run["vsm"]
    solver = vsm["solver"]
    require(internal_vsm["status"] == "available" and internal_vsm["solver"] == solver
            and (solver["upstream_commit"], solver["source_sha256"]) == VSM and solver["packages"]["VSM"] == "2.3.0"
            and vsm["condition"]["speed_ms"] == 8 and vsm["condition"]["fins"] is False
            and vsm["condition"]["elevon_deg"] == vsm["condition"]["thrust_n"] == 0
            and vsm["status"] == "operating_support_gap"
            and (vsm["counts"]["supported_states"], vsm["counts"]["attempted_states"]) == (4, 9),
            "saved R VSM diagnostic binding differs or overstates support")
    profile = bindings["methods"]["profile"]
    policy = profile["policy"]
    require(policy["sha256"] == digest(canonical({key: value for key, value in policy.items() if key != "sha256"}))
            == PROFILE_HASH and profile["package_sha256"] == PROFILE_FILES,
            "saved R installed profile method identity differs")
    versions = dict(aerosandbox="4.2.10", neuralfoil="0.3.3", numpy="2.4.6", scipy="1.18.0")
    require(bindings["methods"]["versions"] == bindings["solver"]["versions"] == versions
            and profile["runtime"] == {key: versions[key] for key in ("numpy", "scipy")}
            and profile["python"].startswith("3.12.14 ")
            and solver["packages"] == versions | {"VSM": "2.3.0", "numba": "0.66.0", "llvmlite": "0.48.0",
                                                  "pandas": "3.0.3", "PyYAML": "6.0.3"},
            "saved R numerical dependencies differ")
    require(all(configuration_digest(arm, profile) == fingerprint for arm, fingerprint in CONFIGS.items()),
            "nominated stock configuration fingerprints do not bind the saved deployment")
    resources = run["work"]["resources"]
    require(resources["numerical_workers"] == RESOURCES["workers"]
            and resources["math_threads_per_worker"] == RESOURCES["math_threads_per_worker"]
            and len(set(resources["allowed_cpus"])) == RESOURCES["cpu_slots"]
            and 0 < resources["peak_sampled_process_tree_rss_bytes"] <= RESOURCES["memory_mib"] * 1024**2,
            "saved R measured resource envelope differs")


def audit_reduced(files, manifest, schemas, direct, direct_result, model):
    preview_exchange = capture(files, "preview03-b19-reduced")
    request, wire, events, receipt = capture(files, "reduced03-b19")
    path = f"designs/flying-wing-1/runs/{manifest['run_id']}"
    result = decode(files[f"{path}/result.json"])
    for payload, kind in ((request, "request"), (wire, "result")):
        validate(payload, schemas, R, kind)
    for event in events:
        validate(event, schemas, R, "event")
    require(receipt["source_roots"] == [] and receipt["routine_experiments"] == [R]
            and {key: value for key, value in preview_exchange[0]["arguments"].items() if key != "preview"}
            == request["arguments"] and result["mission_declaration"] == request["arguments"]["mission_declaration"],
            "reduced preview and dispatch requests differ")
    shared_wire = {key: value for key, value in wire.items() if key not in ("result_path", "timing", "warnings")}
    shared_saved = {key: value for key, value in result.items()
                    if key not in ("evidence_index", "blob_index", "solver_deployment", "timing", "warnings")}
    require(shared_wire == shared_saved and wire["result_path"] == result["result"] == events[-1]["result"]
            and wire["timing"] == result["timing"] | {"committed_receipt_s": events[-1]["elapsed_s"]},
            "reduced wire and saved result differ")
    retained = {row["id"]: row for row in result["warnings"]}
    shown = {row["id"]: row for row in wire["warnings"]}
    added = [shown[key] for key in shown.keys() - retained.keys()]
    require(len(retained) == len(result["warnings"]) and len(shown) == len(wire["warnings"])
            and all(shown.get(key) == row for key, row in retained.items()) and len(added) == 4
            and {row["id"] for row in added} == {"W6-fail", "W12-fail", "flow5_pitch_discrepancy.cruise",
                                                  "flow5_pitch_discrepancy.climb"}
            and all(row["severity"] == "high" and row["source_ids"] == [row["case_id"]]
                    and row["case_id"] in result["mission_result"]["records"] for row in added),
            "reduced client warning projection differs")
    direct_mission = direct_result["mission"]
    require(result["mission"] == direct_mission and result["parent_run_id"] is None
            and result["run_id"] == manifest["run_id"] == events[-1]["run_id"]
            and result["status"] == events[-1]["status"] == "completed" and events[-1]["event"] == "committed"
            and events[1]["event"] == "plan_ready"
            and events[1]["plan_fingerprint"] == result["plan_fingerprint"] == manifest["plan_fingerprint"]
            == PLANS["b19", R], "reduced saved result differs from the completed stock plan")
    require(all(result["bindings"][key] == direct_result["bindings"][key] for key in
                ("input_hashes", "snapshot_hashes", "mission_sha256", "mission_declaration_sha256")),
            "reduced source snapshot differs from the pinned identical physical inputs")
    audit_deployment(result, model)
    diagnostics = {"geometry": "direct", "low-speed.vsm": "unresolved", "flow5.cruise": "direct", "flow5.climb": "direct"}
    require({case["case_id"]: case["support"] for case in result["cases"] if case["case_id"] in diagnostics}
            == diagnostics, "reduced result changed diagnostic support")
    for name in ("scheduler", "result"):
        require(f"{path}/{name}.json" in files, f"saved reduced {name} missing")
    verified(files[f"{path}/scheduler.json"], result["scheduler_evidence"]["sha256"], "saved reduced scheduler")
    vsm = result["vsm"]["blob"]
    verified(files[f"{path}/objects/{vsm}"], vsm, "saved reduced VSM object")
    require(result["blob_index"][vsm] == f"objects/{vsm}", "saved reduced VSM object address differs")
    preview = preview_exchange[1]
    planned = audit_preview(preview_exchange, schemas, "b19", R, direct_mission)
    final = indexed(result["cases"])
    require(planned.keys() == direct.keys() == final.keys() and result["plan_fingerprint_input"] == preview["plan_fingerprint_input"]
            and result["work"]["bounds"] == preview["work_bounds"], "reduced physical roster or plan bounds differ")
    for key, row in planned.items():
        baseline = direct[key]
        for field in ("case_id", "category", "mode", "condition"):
            require(row.get(field) == baseline.get(field) == final[key].get(field), f"{key} changed reduced physical input")
        dependencies = list(baseline["depends_on"])
        if row["category"] == "launch" and row["mode"] == "full" and not row["gap"]:
            dependencies.append(key.removesuffix(".full") + ".off")
        require(row["depends_on"] == final[key]["depends_on"] == dependencies, f"{key} changed reduced dependency")
    return {"cases": len(planned), "configuration": R, "plan_sha256": PLANS["b19", R],
            "schema_events": len(events), "support": dict(Counter(case["support"] for case in final.values()))}


def main():
    source = tar_files(_git("archive", SOURCE, "src/planeopt", "LICENSE", "pyproject.toml"))
    wheel = zip_files(verified(blob(CANDIDATE, f"{BASE}/candidate/{WHEEL}"), WHEEL_HASH, "candidate wheel"))
    wheel_result = audit_wheel(wheel, source)
    schemas = {name: decode(verified(blob(SOURCE, f"{BASE}/contract/{name}"), code, name))
               for name, code in SCHEMAS.items()}
    previews = tar_files(verified(blob(CANDIDATE, f"{BASE}/candidate/stock-previews.tar.gz"), PREVIEW_HASH,
                                  "candidate preview archive"))
    require(set(previews) == {f"candidate-{revision}/{name}" for revision in PRIOR
                              for name in ("request.json", "response.json", "events.jsonl", "receipt.json")},
            "candidate preview archive inventory differs")
    previous_b19 = None
    results = {}
    for revision, (pin, code, preview_path, screen_path) in PRIOR.items():
        path = f"{BASE}/direct/{revision}-client.tar.gz"
        prior = tar_files(verified(blob(pin, path), code, f"{revision} prior archive"))
        previous_preview_request, previous_preview, _, _ = capture(prior, preview_path)
        _, prior_result, _, _ = capture(prior, screen_path)
        exchange = capture(previews, f"candidate-{revision}")
        mission = prior_result["mission"]
        cases = audit_preview(exchange, schemas, revision, D, mission)
        require(exchange[:2] == (previous_preview_request, previous_preview)
                and prior_result["plan_fingerprint_input"] == previous_preview["plan_fingerprint_input"]
                and prior_result["plan_fingerprint"] == PLANS[revision, D],
                f"{revision} candidate plan differs from the prior public physical plan")
        declaration = exchange[0]["arguments"]["mission_declaration"]
        require(declaration == prior_result["mission_declaration"], "candidate declaration changed against prior result")
        expected, roles = derive_roles(revision, declaration, mission)
        audit_roles(cases, revision, expected, roles)
        results[revision] = {"cases": len(cases), "physical_roles": len(roles), "plan_sha256": PLANS[revision, D]}
        if revision == "b19":
            previous_b19 = cases, prior_result
    files, manifest = load_reduced()
    reduced_result = audit_reduced(files, manifest, schemas, *previous_b19, wheel_result["model_sha256"])
    print(json.dumps(dict(wheel=wheel_result, direct_previews=results, reduced=reduced_result), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
