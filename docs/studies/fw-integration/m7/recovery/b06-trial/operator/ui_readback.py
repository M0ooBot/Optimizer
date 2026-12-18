"""Reopen one completed public B06 v2 receipt through the pinned installed Plane UI."""

from argparse import ArgumentParser
from hashlib import file_digest, sha256
from importlib.util import module_from_spec, spec_from_file_location
from math import isfinite
from pathlib import Path
import re
import stat
import subprocess
import sys
from threading import Event
from time import monotonic_ns
from urllib.parse import urlencode


DRIVER_SHA256 = "d3584a49475b8a0dc01abb4e88479ea1b357e3d5c1686426bc8fa7fc0bab60f6"
MEMBERS_SHA256 = "55d464f9e9a17cdad991b45df2645368be7b142071575ee8a3338226d501be65"
BUILD_SHA256 = "4e0d9e391d7cb4fd65fc4954e1feeba894a4c9be48d02e93bb244cdb38b43857"
IMPORTER_SHA256 = "b8866d2211563ff9ee7a5f9230fe31271c1b99abc25afa533d3aff8d3be73c4a"
REVISIONS = {"b06", "b06m7"}
RESULT_KEYS = ("run_id", "revision", "engine", "configuration", "status", "plan_fingerprint", "parent_run_id")
ROLL_HIGH_OFF = tuple(f"warm-expected.launch.initial.off.roll.{sign}.high" for sign in ("minus", "plus"))


def require(test, reason):
    if not test:
        raise ValueError(reason)


def digest(path):
    require(path.resolve(strict=True) == path and path.is_file(), f"Not a canonical regular file: {path}")
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def driver_at(path):
    require(digest(path) == DRIVER_SHA256, "Wrong stock reader bytes. Use corrected 9215cb16 driver")
    spec = spec_from_file_location("pinned_stock_ui_readback", path)
    driver = module_from_spec(spec)
    spec.loader.exec_module(driver)
    return driver


def read_receipt(driver, root, expected, delivery_sha, status):
    receipt_file = root / "receipt.json"
    receipt = driver.decode(driver.bound_file(receipt_file, expected))
    delivery = driver.decode(driver.bound_file(root / "delivery.json", delivery_sha))
    require(receipt["schema"] == "planeopt-fw-receipt-v1" and receipt["tool"] == "screen_design"
            and receipt["status"] == status and receipt["server_cleanup_ok"] is True
            and delivery["receipt_sha256"] == expected, "Client receipt is not a closed saved screen or preview")
    request = driver.decode(driver.bound_file(root / "request.json", receipt["request_sha256"]))
    response = driver.decode(driver.bound_file(root / "response.json", receipt["response_sha256"]))
    require(request["name"] == "screen_design" and request["arguments"]["preview"] is (status == "preview_ready")
            and response["configuration"]["id"] == "stock-direct-v2" and response["engine"] == driver.ENGINE
            and response["revision"] in REVISIONS and response["revision"] == request["arguments"]["candidate_revision"],
            "Client receipt binds a different design revision, configuration or action")
    return receipt, request["arguments"], response, delivery


def bind_receipts(driver, args):
    preview_receipt, preview_args, preview, _ = read_receipt(
        driver, args.preview, args.preview_sha256, args.preview_delivery_sha256, "preview_ready")
    receipt, request, result, delivery = read_receipt(
        driver, args.receipt, args.receipt_sha256, args.delivery_sha256, "committed")
    require(result["plan_fingerprint"] == preview["plan_fingerprint"], "Completed run does not bind the previewed plan")
    require(dict(request, preview=True) == preview_args and receipt["server_command"] == preview_receipt["server_command"],
            "The screen and preview have different declarations, limits or installed servers")
    live = driver.decode(driver.bound_file(args.receipt / "pre_submit_preview.json", receipt["pre_submit_preview_sha256"]))
    require(not live.get("isError") and live["structuredContent"] == preview,
            "The same-server preview before submission differs from the admitted preview")
    run_id = result["run_id"]
    require(driver.RUN_ID.fullmatch(run_id) and request["design_folder"] == driver.FW1,
            "Run identity or design owner is outside the B06 trial")
    root = args.design / "runs" / run_id
    require(root.resolve(strict=True) == root and root / "result.json" == Path(result["result"]),
            "Receipt points outside its owning design run directory")
    saved = driver.decode(driver.bound_file(root / "result.json", receipt["saved_result_sha256"]))
    require(saved["schema"] == "fw-routine-result-v1" and saved["design_folder"] == args.design.name == driver.FW1
            and saved["status"] == "completed" and not saved.get("parent_run_id") and not saved.get("investigation")
            and all(saved.get(key) == result.get(key) for key in RESULT_KEYS),
            "Saved result is partial, a targeted recheck, or differs from the committed receipt")
    observed = driver.named_catalog(saved["cases"])
    planned = driver.named_catalog(preview["cases"])
    require(observed.keys() == planned.keys() and all(
        all(s.get(field) == planned[key].get(field) for field in ("condition", "category", "mode"))
        for key, s in observed.items()), "The committed case roster differs from the preview")
    grid = {key for key, row in planned.items() if row["category"] == "grid"}
    require(grid, "Preview lists no discrete CG station cases")
    driver.WINGS[saved["revision"]] = len(grid)
    wire = driver.bound_file(args.receipt / "events.jsonl", receipt["events_sha256"])
    frames = [driver.decode(line) for line in wire.splitlines()]
    commits = [item for item in frames if item["event"].get("event") == "committed"]
    require(len(commits) == 1 and commits[0]["request_id"] == 2,
            "Commit does not belong to the ordinary request after the same-server preview")
    progress = [item for item in frames if item["request_id"] == commits[0]["request_id"]]
    require(all(isfinite(item["received_s"]) and item["received_s"] >= 0 for item in progress),
            "Invalid client progress time")
    require(progress[-1]["event"] == receipt["commit_notice"]
            and all(progress[-1]["event"].get(key) == saved[key] for key in ("run_id", "status", "result")),
            "Client commit event differs from the receipt or saved result")
    return saved, root, receipt["saved_result_sha256"], progress, grid, delivery


def check_progress(driver, saved, progress, grid):
    trace = driver.progress_evidence(saved, [dict(at_ns=round(item["received_s"] * 1e9),
                                                 message=driver.encode(item["event"])) for item in progress])
    require(grid <= set(trace["complete_sources"]), "Complete CG source IDs differ from the preview")
    return trace


def inventory(root):
    entries = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        mode = path.lstat().st_mode
        require(stat.S_ISDIR(mode) or stat.S_ISREG(mode), "Saved run contains a link or special file")
        entries[relative] = None if stat.S_ISDIR(mode) else digest(path)
    return entries


def add_roll_selections(read, saved, evidence):
    for key in ROLL_HIGH_OFF:
        point = read("get_operating_point", case_id=key)
        case = point["case"]
        require(point["run"]["run_id"] == saved["run_id"] and point["run"]["revision"] == saved["revision"]
                and case["case_id"] == key and case.get("observation_verified") is True
                and case.get("dense_binding") != "mismatch", "Selected high-band power-off roll evidence is misbound")
        evidence["points"][key] = point
    evidence["focused_roll_cases"] = ROLL_HIGH_OFF


_LOCAL_PATH = re.compile(r"(?:[A-Za-z]:[\\/]|\\\\|(?<![\w.])/(?!/)[^\s<>]+)")


def has_local_path(value):
    if isinstance(value, str):
        return bool(_LOCAL_PATH.search(value))
    if isinstance(value, dict):
        return any(has_local_path(key) or has_local_path(item) for key, item in value.items())
    if isinstance(value, (list, tuple)):
        return any(map(has_local_path, value))
    return False


def capture_roll_state(driver, page, case, output):
    from playwright.sync_api import expect

    panel = page.locator("#saved-evidence")
    case_id = case["case_id"]
    point = panel.locator("summary").filter(has_text=re.compile(rf"^point · {re.escape(case_id)}$", re.I)).last
    expect(point).to_be_visible()
    point_detail = point.locator("xpath=..")
    if point_detail.get_attribute("open") is None:
        point.click()
    state = point_detail.locator("summary").filter(has_text=re.compile(r"^state(?: · .+)?$", re.I)).first
    expect(state).to_be_visible()
    state_detail = state.locator("xpath=..")
    if state_detail.get_attribute("open") is None:
        state.click()
    saved = case["point"]["state"]
    if "available_roll_range_deg" in saved:
        actual = driver.field_text(state_detail, "available roll range deg", expect)
        require([float(value) for value in actual.split(", ")] == saved["available_roll_range_deg"],
                "Rendered signed roll range differs from the saved point")
    if "travel_margin_deg" in saved:
        actual = driver.field_text(state_detail, "travel margin deg", expect)
        require(float(actual) == saved["travel_margin_deg"], "Rendered signed roll margin differs from the saved point")
    suffix = "-private" if has_local_path(state_detail.inner_text()) else ""
    state_detail.screenshot(path=output / f"limit-{case_id}{suffix}.png")


def browser(driver, data, output, run_id, evidence, chromium):
    timings = {"exports": []}
    opening, plot_export = driver.installation_browser, driver.plot_export
    private = output / "downloads-private"
    private.mkdir(mode=0o700)
    portable = None
    limiting = {case_id for role, case_id in evidence["governors"].items()
                if case_id and (role == "W3" or role.startswith("W5."))}
    limiting.update(evidence["focused_roll_cases"])
    cruise = evidence["points"][driver.CRUISE]["case"]["point"]["state"]
    start = monotonic_ns()

    def check_open(panel, found, expect):
        expect(panel.get_by_label("Operating case")).to_have_value(driver.CRUISE)
        timings["start_to_confirmed_selection_s"] = (monotonic_ns() - start) / 1e9
        opening(panel, found, expect)
        nav = panel.locator("nav")
        nav.get_by_text("Geometry", exact=True).click()
        expect(panel.get_by_role("heading", name="Geometry", exact=True)).to_be_visible()
        opening(panel, found, expect)
        install = panel.get_by_role("heading", name="Installation · W9 open", exact=True).locator("xpath=..")
        filename = "installation-private.png" if has_local_path(install.inner_text()) else "installation.png"
        install.screenshot(path=output / filename)
        nav.get_by_text("Overview", exact=True).click()
        expect(panel.get_by_role("heading", name="Overview", exact=True)).to_be_visible()
        expect(panel.get_by_label("Operating case")).to_have_value(driver.CRUISE)

    def timed_download(page, button):
        nonlocal portable
        began = monotonic_ns()
        with page.expect_download() as waiting:
            button.click()
        file = Path(waiting.value.path())
        with file.open("rb") as stream:
            raw = stream.read(driver.BYTES + 1)
        require(len(raw) <= driver.BYTES, "Browser export is oversized")
        payload = driver.decode(raw)
        elapsed = (monotonic_ns() - began) / 1e9
        case, series = payload.get("case") or {}, payload.get("series") or {}
        case_id = payload.get("case_id") or case.get("case_id") or series.get("case_id")
        evidence_id = payload.get("evidence_id") or series.get("evidence_id")
        retained = private / f"{len(timings['exports']) + 1:03d}.json"
        with retained.open("xb") as stream:
            stream.write(raw)
        timings["exports"].append(dict(case_id=case_id, evidence_id=evidence_id, elapsed_s=elapsed,
                                       bytes=len(raw), sha256=sha256(raw).hexdigest(), file=retained.name))
        if case_id == driver.CRUISE and evidence_id == f"{driver.CRUISE}:native-strips" and not has_local_path(payload):
            portable = retained
        if case and case_id in limiting:
            require(driver.ROLE.fullmatch(case_id), "Unsafe case identity in browser export")
            if case_id in evidence["focused_roll_cases"]:
                capture_roll_state(driver, page, case, output)
            else:
                suffix = "-private" if has_local_path(page.locator("body").inner_text()) else ""
                page.screenshot(path=output / f"limit-{case_id}{suffix}.png")
        return payload

    def cruise_power(page, panel, chart, run, expect):
        result = plot_export(page, panel, chart, run, expect)
        if result["case_id"] != driver.CRUISE:
            return result
        nav = panel.locator("nav")
        nav.get_by_text("Propulsion", exact=True).click()
        expect(panel.get_by_role("heading", name="Propulsion", exact=True)).to_be_visible()
        expect(panel.get_by_label("Operating case")).to_have_value(driver.CRUISE)
        power = cruise.get("electrical_power_w")
        require(type(power) in (int, float) and isfinite(power), "Saved powered cruise lacks electrical demand")
        field = panel.locator("dt", has_text=re.compile(r"^electrical power w$", re.I)).first
        expect(field).to_be_visible()
        value = float(field.locator("xpath=following-sibling::dd[1]").inner_text())
        require(value == power, "Rendered electrical power differs from the saved point")
        timings["propulsion"] = dict(case_id=driver.CRUISE, electrical_power_w=value)
        page.screenshot(path=output / "propulsion.png")
        nav.get_by_text("Wing loading", exact=True).click()
        expect(panel.get_by_role("heading", name="Wing loading", exact=True)).to_be_visible()
        return result

    driver.installation_browser = check_open
    driver.downloaded = timed_download
    driver.plot_export = cruise_power
    observed = driver.browser_checks(data, output, run_id, evidence, chromium)
    require("propulsion" in timings and timings["exports"], "Browser did not verify power and export readback")
    if portable is not None:
        export = output / "wing-loading-export.json"
        with export.open("xb") as stream:
            stream.write(portable.read_bytes())
        timings["portable_export"] = dict(file=export.name, sha256=digest(export))
    return observed, timings


def verified_ui_payload(driver, args):
    roster = driver.canonical_value(driver.bound_file(args.members, MEMBERS_SHA256))
    members = {name: member["oid"] for name, member in roster.items()}
    importer = args.ui / "plane_ui" / "optimizer_results.py"
    require(digest(args.build) == BUILD_SHA256 and digest(importer) == IMPORTER_SHA256, "Plane UI packaging pin differs")
    driver.deployed_members(args.ui, members)
    driver.build_members(args.build, members)
    return members


def ui_environment(args):
    require(sys.platform == "linux" and sys.flags.isolated and sys.dont_write_bytecode,
            "Use the admitted Linux UI interpreter with -I -B")
    driver = driver_at(args.driver)
    runtime = driver.canonical_value(driver.bound_file(args.runtime, args.runtime_sha256))
    chromium, origins = driver.runtime_pins(runtime, (args.ui,), {"python": {"sha256": runtime["python_sha256"]}})
    verified_ui_payload(driver, args)
    return driver, chromium, origins


def run(args):
    driver, chromium, origins = ui_environment(args)
    saved, root, result_sha, progress, grid, delivery = bind_receipts(driver, args)
    protected = [args.design, args.receipt, args.preview, args.driver.parent, args.runtime.parent,
                 args.ui, args.build, args.members, Path(sys.prefix).resolve(), chromium.parent]
    driver.private_output(args.output, protected)
    require(root.stat().st_dev == args.output.parent.stat().st_dev and subprocess.check_output(
        ["/usr/bin/findmnt", "-n", "-o", "FSTYPE", "-T", str(root)], text=True).strip() == "ext4",
        "Readback output and sealed run require the same ext4 device")
    model = saved["bindings"]["model_sha256"]
    driver.check_model(model)
    args.output.mkdir(mode=0o700)
    sys.pycache_prefix = str(args.output / "unused-bytecode")
    before = inventory(root)
    driver.write_new(args.output / "saved-inventory-before.json", before)
    try:
        import_results = driver.load_ui(args.ui, origins)
        data = args.output / "ui-store"
        mark = monotonic_ns()
        require(import_results(args.design, data, driver.STUDY, [saved["run_id"]]) == 1,
                "Pinned importer did not register the selected saved run")
        import_s = (monotonic_ns() - mark) / 1e9
        driver.write_new(args.output / "selection.json", dict(
            schema="fw-b06-trial-ui-selection-v1", result_sha256=result_sha, model_sha256=model,
            plane_ui_revision=driver.UI_REV, run_id=saved["run_id"], revision=saved["revision"],
        ))
        mark = monotonic_ns()
        trace = check_progress(driver, saved, progress, grid)
        with driver.fresh_adapter(root, {"result_sha256": result_sha, "model_sha256": model},
                                  args.output / "adapter.stderr") as read:
            evidence = driver.collect(read, saved, trace)
            add_roll_selections(read, saved, evidence)
            for phase in driver.FLOWS:
                case = read("get_operating_point", case_id=phase)["case"]
                require(case["status"] == "excluded" and "contour" in case.get("reason", "").lower(),
                        "Saved B06 Flow5 selector lost its contour exclusion")
            original = {"warnings": evidence["warnings"], "gaps": driver.paginate(
                read, "list_results", saved["run_id"], "gaps", cursor_key="gaps", section="gaps")[1]}
        driver.write_new(args.output / "adapter.json", evidence)
        adapter_s = (monotonic_ns() - mark) / 1e9
        mark = monotonic_ns()
        bridge = driver.bridge_checks(data, saved["run_id"], original, evidence)
        import_and_bridge_s = import_s + (monotonic_ns() - mark) / 1e9
        driver.write_new(args.output / "bridge.json", bridge)
        rendered, timings = browser(driver, data, args.output, saved["run_id"], evidence, chromium)
    finally:
        after = inventory(root)
        driver.write_new(args.output / "saved-inventory-after.json", after)
        require(before == after and after["result.json"] == result_sha, "Saved files changed during the UI readback")
    driver.check_model(model)
    artifacts = {path.name: digest(path) for path in args.output.glob("*.png")}
    from planeopt.fw_routine_compare import _roll_basis

    limits = {}
    for criterion, case_id in evidence["governors"].items():
        if case_id is None:
            limits[criterion] = None
            continue
        case = evidence["points"][case_id]["case"]
        point = case.get("point", {})
        state = point.get("state", {})
        limits[criterion] = dict(case_id=case_id, condition=case["condition"], status=case["status"],
                                 support=case["support"], reason=case.get("reason"),
                                 checks=point.get("checks"), roll_travel_basis=_roll_basis(state),
                                 roll_travel_margin_deg=state.get("travel_margin_deg"))
    driver.write_new(args.output / "readback.json", dict(
        schema="fw-b06-trial-ui-readback-v1", run_id=saved["run_id"], revision=saved["revision"],
        result_sha256=result_sha, receipt_sha256=args.receipt_sha256, preview_receipt_sha256=args.preview_sha256,
        delivery_sha256=args.delivery_sha256, preview_delivery_sha256=args.preview_delivery_sha256,
        receipt_deadline_missed=delivery.get("receipt_deadline_missed"),
        runtime_sha256=args.runtime_sha256, corrected_driver_sha256=DRIVER_SHA256,
        plane_ui_revision=driver.UI_REV, plane_ui_members_sha256=MEMBERS_SHA256, model_sha256=model,
        installation=evidence["geometry"]["geometry"]["installation"], browser=rendered, bridge=bridge,
        limiting_cases=limits, focused_roll_cases=list(evidence["focused_roll_cases"]),
        low_speed=evidence["vsm"], warning_count=len(evidence["warnings"]),
        saved_inventory_files=sum(value is not None for value in before.values()), screenshots_sha256=artifacts,
        adapter_s=adapter_s, import_and_bridge_s=import_and_bridge_s, timings=timings,
        guarded_process_closure_required=True,
    ))
    print(args.output / "readback.json")


def open_saved(args):
    driver, _, origins = ui_environment(args)
    driver.load_ui(args.ui, origins)
    from plane_ui.optimizer import OptimizerStore

    store_path = args.readback / "ui-store"
    require(store_path.resolve(strict=True) == store_path, "Saved UI store path differs")
    receipt = driver.decode((args.readback / "selection.json").read_bytes())
    require(receipt["schema"] == "fw-b06-trial-ui-selection-v1" and receipt["plane_ui_revision"] == driver.UI_REV,
            "Supply a saved selection from the pinned Plane UI reader")
    driver.check_model(receipt["model_sha256"])
    study, = OptimizerStore(store_path).studies(driver.FW1)
    target, = study["runs"]
    require(study["id"] == driver.STUDY and target["id"] == receipt["run_id"], "Saved UI store identity differs")
    if not (args.readback / "readback.json").is_file():
        print("Opening saved support for manual review. Automated readback coverage is incomplete.", file=sys.stderr)
    with driver.read_only_ui_server(store_path) as port:
        query = urlencode(dict(aircraft=driver.FW1, study=driver.STUDY, run=target["id"], case=driver.CRUISE))
        print(f"http://127.0.0.1:{port}/#results?{query}", flush=True)
        try:
            Event().wait()
        except KeyboardInterrupt:
            pass


def main():
    parser = ArgumentParser(description=__doc__)
    open_mode = len(sys.argv) > 1 and sys.argv[1] == "open"
    operation_paths = ("readback",) if open_mode else ("design", "preview", "receipt", "output")
    for path in (*operation_paths, "driver", "ui", "build", "members", "runtime"):
        parser.add_argument(f"--{path}", type=lambda name: Path(name).absolute(), required=True)
    for name in (("runtime",) if open_mode else ("preview", "preview-delivery", "receipt", "delivery", "runtime")):
        parser.add_argument(f"--{name}-sha256", required=True)
    try:
        if open_mode:
            open_saved(parser.parse_args(sys.argv[2:]))
        else:
            run(parser.parse_args())
    except (OSError, TypeError, KeyError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"B06 saved UI readback held. {error}\n")


if __name__ == "__main__":
    main()
