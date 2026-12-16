"""Focused mutations for the standalone public B06 outer-wing integration."""

from copy import deepcopy
import json
from math import cos, radians, sin

import pytest

import strips


def fixture():
    return (
        strips.Strip(1, -1.4, -1.2, 200.),
        strips.Strip(2, -1.2, -.8, 4.),
        strips.Strip(3, -.8, 0., 8.),
        strips.Strip(4, 0., .7, 14.),
        strips.Strip(5, .7, 1.2, 10.),
        strips.Strip(6, 1.2, 1.4, -250.),
    )


def test_one_fixed_region_clips_both_sides_and_excludes_fin_lift():
    result = strips.integrate(fixture(), 1.2, 1.)
    assert result == pytest.approx(dict(wing_region_lift_n=30., outer_region_lift_n=12., outer_fraction=.4))


def test_native_signed_section_load_is_not_replaced_by_absolute_load():
    rows = list(fixture())
    rows[2] = strips.Strip(3, -.8, 0., -8.)
    result = strips.integrate(rows, 1.2, 1.)
    assert result == pytest.approx(dict(wing_region_lift_n=14., outer_region_lift_n=8., outer_fraction=8. / 14.))


@pytest.mark.parametrize(("change", "message"), [
    ("duplicate", "duplicate strip identity"),
    ("missing", "coverage gap or overlap"),
    ("compensating", "coverage gap or overlap"),
    ("joint", "crosses the independently bound wing/fin joint"),
    ("negative_width", "invalid projected strip"),
    ("nonfinite", "invalid projected strip"),
])
def test_bad_strip_inventory_cannot_pass_as_the_matched_region(change, message):
    rows = list(fixture())
    if change == "duplicate":
        rows.append(rows[2])
    elif change == "missing":
        del rows[2]
    elif change == "compensating":
        # Aggregate main-wing width is unchanged because a 0.1 m gap is
        # canceled by a 0.1 m overlap. Both are inside the common region.
        rows[2] = strips.Strip(3, -.7, .1, 8.)
    elif change == "joint":
        rows[5] = strips.Strip(6, 1.1, 1.4, 9.)
    elif change == "negative_width":
        rows[3] = strips.Strip(4, .7, 0., 14.)
    else:
        rows[3] = strips.Strip(4, 0., .7, float("nan"))
    with pytest.raises(ValueError, match=message):
        strips.integrate(rows, 1.2, 1.)


def test_native_projection_rotates_body_force_and_reverses_grid_order(monkeypatch):
    names = ("wing right", "wing left")
    tables = [(names[0], 12, {1: (0., .25, 0., 1., 2.), 2: (0., .75, 0., 1., 2.)}),
              (names[1], 12, {3: (0., -.5, 0., 1., 2.)})]
    # The right edge list begins with the second force row.
    edges = [(names[0], 12, [(0., 1., 0.), (0., .5, 0.), (0., 0., 0.)]),
             (names[1], 12, [(0., 0., 0.), (0., -1., 0.)])]
    records = {1: [0.] * 7 + [.5, 0., -.2], 2: [0.] * 7 + [-.2, 0., .1], 3: [0.] * 10}
    monkeypatch.setattr(strips, "_surface_tables", lambda _: iter(tables))
    monkeypatch.setattr(strips, "_leading_edges", lambda _: iter(edges))
    monkeypatch.setattr(strips, "table", lambda *_: records)
    monkeypatch.setattr(strips, "assignments", lambda _: {"Alpha": 30., "Beta": 0.})
    projected = strips.project_native(dict.fromkeys(("totals.txt", "strips.txt", "cpoml.dat", "body.txt"), b""), 2., 1.)
    assert [(p.identity, p.left_m, p.right_m) for p in projected] == [(1, 0., .5), (2, .5, 1.), (3, -1., 0.)]
    assert projected[0].lift_n == pytest.approx(2 * (.5 * sin(radians(30)) + .2 * cos(radians(30))))
    assert projected[1].lift_n == pytest.approx(2 * (-.2 * sin(radians(30)) - .1 * cos(radians(30))))


def bound_fixture():
    key = strips.CASES[0]
    condition = dict(day="warm", mass_case="expected", placement="pack_forward", speed_m_s=12)
    state = dict(state_id=3, status="supported", alpha_deg=5., elevator_deg=1., aileron_deg=0.,
                 lift_n=8., thrust_n=0., loads={"strips": [{"strip_id": 1}]}, condition={"point": key},
                 profile={"coverage": dict(complete=True, supported_strips=1, total_strips=1)})
    record = dict(id=key, observation_hashes={"full": "abc"}, condition=condition, phase="cruise",
                  mode="off", execution="dispatched", shared_from=None, state=state)
    case = dict(case_id=key, category="cruise", mode="off", condition=condition)
    compact = deepcopy(record)
    compact["state"]["loads"].pop("strips")
    run = dict(cases=[case], mission_result={"records": {key: compact}})
    return key, run, deepcopy(state), deepcopy(record)


@pytest.mark.parametrize(("fault", "message"), [
    ("revision", "unbound or substituted cruise"),
    ("attempt", "selected native observation"),
    ("placement", "unbound or substituted cruise"),
    ("gap", "incomplete selected strip/profile support"),
    ("compact_load", "compact native loads differ"),
    ("alias", "unbound or substituted cruise"),
])
def test_bound_case_rejects_valid_looking_but_unmatched_state(fault, message):
    key, run, attempt, evidence = bound_fixture()
    assert strips.bound_case(run, key, attempt, evidence) == run["mission_result"]["records"][key]
    if fault == "revision":
        evidence["observation_hashes"]["full"] = "foreign"
    elif fault == "attempt":
        attempt["state_id"] = 4
    elif fault == "placement":
        evidence["condition"]["placement"] = "pack_aft"
    elif fault == "gap":
        evidence["state"]["profile"]["coverage"]["complete"] = False
    elif fault == "compact_load":
        run["mission_result"]["records"][key]["state"]["loads"]["totals"] = {"CL": .4}
    else:
        evidence["shared_from"] = strips.CASES[-1]
    with pytest.raises(ValueError, match=message):
        strips.bound_case(run, key, attempt, evidence)


@pytest.mark.parametrize(("fault", "message"), [
    ("case", "unique returned native attempt"),
    ("lattice", "unique returned native attempt"),
    ("ambiguous", "unique returned native attempt"),
    ("chronology", "native case event order differs"),
    ("unaccounted", "client case accounting excludes"),
])
def test_unique_native_return_must_be_the_accounted_case_source(fault, message):
    key, run, _, _ = bound_fixture()
    raw = {"commands.txt": b"the command", "airplane.avl": b"the lattice"}
    event = dict(case_id=key, method="avl", operating_point=3,
                 command_sha256=strips.sha256(raw["commands.txt"]).hexdigest(),
                 lattice_sha256=strips.sha256(raw["airplane.avl"]).hexdigest(),
                 attempt_id="avl:5:3", work_id=key, pid=5, worker_pid=7, start_ticks=3)
    recorded = [
        dict(event, event="native_started", sequence=1),
        dict(event, event="native_finished", sequence=2, returncode=0, status="returned", point_returned=True),
        dict(event="case_accounted", case_id=key, sequence=3, status="supported", execution="dispatched",
             source_ids=[event["attempt_id"]]),
    ]
    assert strips.native_attempt(run, key, raw, recorded, client_trace=True) == event["attempt_id"]
    if fault == "case":
        recorded[1]["case_id"] = strips.CASES[-1]
    elif fault == "lattice":
        recorded[1]["lattice_sha256"] = "a" * 64
    elif fault == "ambiguous":
        recorded.append(dict(recorded[1]))
    elif fault == "chronology":
        recorded[2]["sequence"] = 1
    else:
        recorded[2]["source_ids"] = ["foreign"]
    with pytest.raises(ValueError, match=message):
        strips.native_attempt(run, key, raw, recorded, client_trace=True)


def test_manifest_selects_the_exact_shape_arms_and_rejects_duplicate_parent(monkeypatch):
    runs = [dict(revision=revision, result_sha256=digest, parent=None)
            for revision, digest in strips.RESULT_HASHES.items()]
    child = dict(revision="b06", result_sha256="f" * 64, parent="a power-only child")
    manifest = {"schema": "fw-m7-public-archive-v1", "runs": [runs[0], child, runs[1]]}
    monkeypatch.setattr(strips, "git_blob", lambda *_: json.dumps(manifest).encode())

    def opened():
        digest = strips.sha256(json.dumps(manifest).encode()).hexdigest()
        return strips.Archive("manifest-revision", "manifest-location", digest)

    assert opened().runs == dict(zip(strips.REVISIONS, runs, strict=True))
    manifest["runs"].append(runs[0])
    with pytest.raises(ValueError, match="unique published b06 shape arm"):
        opened()
