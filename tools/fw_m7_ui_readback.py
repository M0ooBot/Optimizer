"""Verify saved M7 parent and child evidence through the pinned local Plane UI."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from math import isclose, isfinite
import re
from pathlib import Path
from threading import Thread
from tempfile import TemporaryDirectory
from urllib.parse import urlencode

from planeopt.fw_results import inspect_saved
from planeopt.fw_successor_routine_store import read_object, read_parent


def require(test, reason):
    if not test:
        raise ValueError(reason)


def distinct_propulsion(point):
    state = point["point"]["state"]
    aerodynamic = state["aerodynamic_input"]
    installed = state["installed_propulsion"]
    require("thrust_n" not in aerodynamic and "power_mode" not in aerodynamic,
            "Inviscid aerodynamic metadata claims installed thrust or mode")
    require(aerodynamic == state["loads"]["condition"], "Aerodynamic metadata differs from the saved AVL input")
    require(installed["thrust_n"] == state["thrust_n"], "Installed thrust differs between the case and its state")
    require(installed["thrust_body_n"] == state["thrust_body_n"], "Installed thrust vectors disagree")
    if installed["mode"] == "off":
        require(installed["thrust_n"] == 0 and not any(installed["thrust_body_n"]),
                "Power-off evidence has nonzero propulsion loads")
    else:
        require(installed["thrust_n"] > 0, "Powered example has no observed or attempted thrust")
    return installed


def _case(record, powered, selected=None):
    dense = record["evidence_index"]
    for key, row in record["mission_result"]["records"].items():
        state = row["state"]
        installed = state.get("installed_propulsion", {})
        if key not in dense or not dense[key].get("attempts") or (selected is not None and key not in selected):
            continue
        if powered and installed.get("mode") in ("level", "full", "steady") and (installed.get("thrust_n") or 0.) > 0:
            return key
        if not powered and row["phase"] == "cruise" and installed.get("mode") == "off" and installed.get("thrust_n") == 0:
            return key
    raise ValueError(f"No {'powered selection' if powered else 'power-off cruise observation'} has raw evidence")


def _selection(record, case):
    attempt_book = record["evidence_index"][case]["attempts"]
    for number in sorted(attempt_book, key=int, reverse=True):
        native = attempt_book[number]["native"]
        if "commands.txt" in native and attempt_book[number].get("state"):
            return number, native["commands.txt"], attempt_book[number]["state"]
    raise ValueError(f"No retained commands and state for {case}")


def agent_evidence(source, run, record, route, *, powered, selected=None):
    case = _case(record, powered, selected)
    point = inspect_saved(source, run, "get_operating_point", case_id=case)
    installed = distinct_propulsion(point["case"])
    series = f"{case}:native-strips"
    require(series in point["evidence_ids"], "The saved native strip series is unavailable in the case index")
    spanwise = inspect_saved(source, run, "get_spanwise_data", case_id=case, evidence_id=series, limit=64)
    require(spanwise["rows"], "The archived native strips are empty")
    geometry = inspect_saved(source, run, "get_design_geometry")
    installation = geometry["geometry"]["installation"]
    require(installation["model"] == "uncut" and installation["W9"] == "open"
            and installation["cutout"]["required_disc_clearance_mm"] == 15,
            "Saved installation lost its uncut geometry or open CAD clearance")
    require(installation["motor"]["station_xyz_m"] and installation["motor"]["thrust_point_xyz_m"]
            and installation["propeller_disc"]["station_xyz_m"], "Motor, thrust point and disc stations are required")
    number, command_digest, attempt_digest = _selection(record, case)
    raw = inspect_saved(source, run, "get_raw_solver_output", case_id=case, artifact_id=f"{number}:commands.txt")
    from base64 import b64decode

    require(sha256(b64decode(raw["data"])).hexdigest() == command_digest, "The native command artifact does not bind to its attempt")
    attempt = json.loads(read_object(route, attempt_digest))
    attempted = distinct_propulsion({"point": {"state": attempt}})
    require((attempted["thrust_n"] > 0) == powered, "The attempt's applied propulsion differs from its case")
    inventory = inspect_saved(source, run, "list_results", section="warnings", limit=256)
    return dict(case=case, series=series, point=point, spanwise=spanwise, geometry=geometry,
                warnings=inventory.get("warnings", []), stored_warnings=record.get("warnings", []),
                attempt_id=number, raw_commands_sha256=command_digest, attempt_state_sha256=attempt_digest,
                installed=installed, attempted=attempted)


def read_bridge(data, run_id, evidence):
    from plane_ui.optimizer import FW1_ID, OptimizerStore
    from plane_ui.optimizer_results import read_result

    store = OptimizerStore(data)
    study, = store.studies(FW1_ID)
    root = store.root / FW1_ID / study["id"]
    run = next(row for row in study["runs"] if row["id"] == run_id)

    def load(action, **options):
        return read_result(root, study, run, action, "?" + urlencode(options))

    require(load("get_operating_point", case_id=evidence["case"]) == evidence["point"],
            "Plane UI operating point differs from the saved reader")
    require(load("get_spanwise_data", case_id=evidence["case"], evidence_id=evidence["series"], limit=64)
            == evidence["spanwise"], "Plane UI strip values or units differ from saved evidence")
    require(load("get_design_geometry") == evidence["geometry"], "Plane UI installation differs from the saved reader")
    warning_page = load("list_results", section="warnings", limit=256)
    require(warning_page["warnings"] == evidence["warnings"], "Plane UI warning IDs differ from the saved reader")


def strip_rows(design, run, evidence):
    page = evidence["spanwise"]
    rows = list(page["rows"])
    while page["next_cursor"] is not None:
        page = inspect_saved(design, run, "get_spanwise_data", case_id=evidence["case"],
                             evidence_id=evidence["series"], limit=64, cursor=page["next_cursor"])
        require(page["first_row"] == len(rows), "Saved strip pages are out of order")
        rows.extend(page["rows"])
    require(len(rows) == page["total_rows"], "Saved strip series is incomplete")
    return rows


def check_strip_plot(page, panel, evidence, expected_rows):
    from playwright.sync_api import expect

    series = panel.locator("p.ev-key").filter(has_text=re.compile(f"^{re.escape(evidence['series'])}$"))
    export = series.locator("xpath=preceding-sibling::*[1]").get_by_role("button", name="Export JSON")
    with page.expect_download() as captured:
        export.click()
    data = json.loads(Path(captured.value.path()).read_bytes())
    require(data["rows"] == expected_rows and data["series"]["evidence_id"] == evidence["series"]
            and data["series"]["case_id"] == evidence["case"]
            and data["run"]["run_id"] == evidence["point"]["run"]["run_id"],
            "Browser-exported strip rows differ from the saved reader")
    x, y = data["chart"]["x"], data["chart"]["y"]
    require(x["field"] == "y_m" and x["units"] == "m" and y["units"] == evidence["spanwise"]["columns"][y["field"]],
            "The browser chart uses different span or quantity units from the saved reader")
    expect(panel.locator(".ev-chart")).to_be_visible()
    station = panel.get_by_label("Station probe")
    def finite(value):
        return type(value) in (int, float) and isfinite(value)

    rows = sorted((row for row in expected_rows if finite(row.get("y_m"))), key=lambda row: row["y_m"])
    invalid = {"gap", "failed", "unavailable", "unsupported", "partial", "invalid", "unresolved"}
    valid = [
        (index, row) for index, row in enumerate(rows)
        if finite(row.get(y["field"])) and row.get("operating_supported") is not False
        and row.get("sample_operating_supported") is not False
        and row.get("supported") is not False and row.get("converged") is not False
        and (row.get("support") or row.get("status")) not in invalid
    ]
    require(valid, "The saved strip series has no supported plotted extrema")
    extrema = {}
    for label, select in (("minimum", min), ("maximum", max)):
        index, row = select(valid, key=lambda item: item[1][y["field"]])
        station.evaluate("(input, i) => { input.value = i; input.dispatchEvent(new Event('input')); }", index)
        text = station.get_attribute("aria-valuetext")
        span, value = text.split(" · ", 1)
        number, unit = value.rsplit(" ", 1)
        require(unit == y["units"] and isclose(float(number), row[y["field"]], rel_tol=5e-6, abs_tol=1e-12)
                and isclose(float(span.removesuffix(" mm")), row["y_m"] * 1000, rel_tol=5e-6, abs_tol=1e-12),
                "The plotted station extremum differs from the exact strip row")
        extrema[label] = dict(value=row[y["field"]], y_m=row["y_m"], displayed=text)
    digest = sha256(json.dumps(expected_rows, sort_keys=True, allow_nan=False).encode()).hexdigest()
    return dict(rows=len(expected_rows), rows_sha256=digest, quantity=y["field"], units=y["units"], **extrema)


def render(data, output, runs, rows_by_label):
    from cfd.studies import Studies
    from plane_ui.server import serve
    from playwright.sync_api import expect, sync_playwright

    with serve(Studies(data), 0) as server, sync_playwright() as client:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with client.chromium.launch(args=["--disable-gpu"]) as browser:
                events = []
                observed = {}
                for label, run_id, evidence in runs:
                    # Initialize the evidence panel from this run's URL in a fresh document.
                    page = browser.new_page(viewport={"width": 1366, "height": 860})
                    page.set_default_timeout(15000)
                    page.on("pageerror", lambda error: events.append(str(error)))
                    panel = page.locator("#saved-evidence")
                    nav = panel.locator("nav")
                    query = urlencode(dict(aircraft="flying-wing-1", study="m7", run=run_id,
                                           case=evidence["case"], series=evidence["series"], view="overview"))
                    page.goto(f"http://127.0.0.1:{server.server_port}/#results?{query}")
                    expect(panel.get_by_label("Revision / saved run")).to_have_value(run_id)
                    expect(panel.get_by_text("Inspect geometry")).to_be_visible()
                    installation = evidence["geometry"]["geometry"]["installation"]
                    expect(panel.get_by_text("Installation · W9 open", exact=True)).to_be_visible()
                    expect(panel.get_by_text(re.compile("15 mm post-cut disc clearance"))).to_be_visible()
                    expect(panel.get_by_text(re.compile("uncut", re.I)).first).to_be_visible()
                    expect(panel.get_by_text(installation["cutout"]["state"], exact=True).first).to_be_visible()
                    for name, xyz in (
                        ("motor xyz m", installation["motor"]["station_xyz_m"]),
                        ("thrust xyz m", installation["motor"]["thrust_point_xyz_m"]),
                        ("disc xyz m", installation["propeller_disc"]["station_xyz_m"]),
                    ):
                        field = panel.locator("dt", has_text=re.compile(f"^{name}$", re.I)).first
                        expect(field).to_be_visible()
                        displayed = [float(number) for number in field.locator("xpath=following-sibling::dd[1]")
                                     .inner_text().split(", ")]
                        require(len(displayed) == 3 and all(isclose(a, b, abs_tol=1e-12)
                                                            for a, b in zip(displayed, xyz)),
                                f"The rendered {name} differs from the archived station")
                    for interference in set((installation["interference"]["motor"], installation["interference"]["disc"])):
                        expect(panel.get_by_text(interference, exact=True).first).to_be_visible()
                    warning_gaps = []
                    for row in evidence["stored_warnings"]:
                        warning_id = row["id"]
                        if any(w.get("warning") == warning_id for w in evidence["warnings"]):
                            expect(panel.locator(".ev-flag").filter(has_text=warning_id.replace("_", " ")).first).to_be_visible()
                        else:
                            warning_gaps.append(warning_id)
                    stability = [w for w in evidence["warnings"] if w.get("criterion") in {"W6", "W12"}]
                    for warning in stability:
                        card = panel.locator(".ev-flag").filter(has_text=warning["warning"].replace("_", " "))
                        expect(card.filter(has_text=warning["criterion"]).filter(has_text=warning["case_id"]).first).to_be_visible()
                        value = f"{warning['value']:.6g} {warning['units']} · limit {warning['limit']:.6g}"
                        expect(panel.locator("strong").filter(has_text=value).first).to_be_visible()
                    flow5_gaps = {row["reason"] for row in evidence["stored_warnings"]
                                  if row["id"] in {"flow5.cruise-coverage", "flow5.climb-coverage"}}
                    for reason in flow5_gaps:
                        expect(panel.get_by_text(reason, exact=True).first).to_be_visible()
                    gaps = panel.get_by_role("heading", name=re.compile(r"^Indexed evidence gaps · \d+$"))
                    expect(gaps).to_be_visible()
                    observed[label] = dict(warning_ids_absent_from_ui_catalog=warning_gaps,
                                           stability_warnings=[w["criterion"] for w in stability],
                                           gaps_heading=gaps.inner_text(), flow5_coverage_reasons=sorted(flow5_gaps))
                    page.screenshot(path=output / f"{label}-overview.png")
                    nav.get_by_text("Wing loading", exact=True).click()
                    expect(panel.get_by_label("Operating case")).to_have_value(evidence["case"])
                    observed[label]["wing_loading"] = check_strip_plot(page, panel, evidence, rows_by_label[label])
                    page.screenshot(path=output / f"{label}-wing-loading.png")
                    nav.get_by_text("Propulsion", exact=True).click()
                    field = panel.locator("dt", has_text=re.compile(r"^thrust n$", re.I)).first
                    expect(field).to_be_visible()
                    thrust = float(field.locator("xpath=following-sibling::dd[1]").inner_text())
                    require(isclose(thrust, evidence["installed"]["thrust_n"], abs_tol=1e-12),
                            "Rendered thrust differs from the saved installed propulsion")
                    observed[label].update(rendered_thrust_n=thrust)
                    if parent_id := evidence["point"]["run"]["parent_run_id"]:
                        summary = panel.locator("summary", has_text=re.compile(r"^Run provenance$")).first
                        summary.click()
                        details = summary.locator("xpath=..")
                        expect(details.get_by_text(parent_id, exact=True)).to_be_visible()
                    page.screenshot(path=output / f"{label}-propulsion.png")
                    page.close()
                require(not events, f"Plane UI page errors: {events}")
                return observed
        finally:
            server.shutdown()
            worker.join()


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("design", type=Path)
    parser.add_argument("parent")
    parser.add_argument("child")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    design, output = args.design.resolve(strict=True), args.output.resolve()
    output.mkdir(parents=True)
    parent, parent_route, parent_digest = read_parent(design, args.parent)
    child, child_route, child_digest = read_parent(design, args.child)
    require(child["parent_run_id"] == args.parent, "The supplied child does not belong to the supplied parent")
    require(child["input_hashes"]["parent_result_sha256"] == parent_digest,
            "The child's parent hash differs from the saved parent bytes")
    selected = (child.get("investigation") or {}).get("selected")
    require(selected, "The saved child has no recorded investigation selections")
    runs = [
        ("parent-powered", args.parent, agent_evidence(design, args.parent, parent, parent_route, powered=True)),
        ("child-powered", args.child, agent_evidence(design, args.child, child, child_route,
                                                      powered=True, selected=selected)),
        ("child-off", args.child, agent_evidence(design, args.child, child, child_route, powered=False)),
    ]
    rows_by_label = {label: strip_rows(design, run, evidence) for label, run, evidence in runs}
    inherited = runs[-1][-1]
    prior_off = inspect_saved(design, args.parent, "get_operating_point", case_id=inherited["case"])
    require(prior_off["case"]["point"] == inherited["point"]["case"]["point"],
            "The child changed its inherited power-off observation")
    from plane_ui.optimizer_results import import_results

    with TemporaryDirectory(prefix="plane-ui-m7-", dir=output.parent) as directory:
        data = Path(directory)
        require(import_results(design, data, "m7", [args.parent, args.child]) == 2,
                "Plane UI did not import both immutable runs")
        for _, run, evidence in runs:
            read_bridge(data, run, evidence)
        rendered = render(data, output, runs, rows_by_label)
    require(read_parent(design, args.parent)[2] == parent_digest and read_parent(design, args.child)[2] == child_digest,
            "A source record changed during Plane UI inspection")
    (output / "readback.json").write_text(json.dumps(dict(
        schema="fw-routine-plane-ui-readback-v1",
        runs={label: dict(run_id=run_id, **evidence) for label, run_id, evidence in runs},
        parent_sha256=parent_digest, child_sha256=child_digest, rendered=rendered,
    ), indent=2, allow_nan=False) + "\n", encoding="utf8")
    print(output)


if __name__ == "__main__":
    main()
