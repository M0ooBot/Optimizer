"""Module-level flying-wing study doubles that spawned case workers can import.

A spawned case worker imports this module when it unpickles the study, and the
import installs the same solver doubles there that a test installs in the
evaluation process with `install`. Environment variables set before the
evaluation starts its workers select the unresolved cases.
"""

import multiprocessing
import os
from types import SimpleNamespace

from planeopt import mvp_fw_study
from planeopt.mvp_fw_study import _LEVELS, _Study
from planeopt.mvp_runtime import stage

ROOT_LE = .020
# The evaluation process ID. A solver double called in that process fails the run.
MAIN_PID = "PLANEOPT_TEST_STUDY_MAIN_PID"
# "fast": the design day's fast trims are unavailable. "roll": AVL roll effectiveness is unresolved.
GAP = "PLANEOPT_TEST_STUDY_GAP"


def _solver_call(kind):
    main = os.environ.get(MAIN_PID)
    if main and int(main) == os.getpid():
        raise AssertionError(f"A {kind} solve ran in the evaluation process")
    return stage("fixture_solver_state", kind=kind)


class Section:
    def __init__(self, x):
        self.xyz_le = (x, 0., 0.)


class Wing:
    symmetric = True

    def __init__(self):
        self.xsecs = [Section(ROOT_LE)]

    def _compute_xyz_te_of_WingXSec(self, index):
        return ROOT_LE + .320, 0., 0.


class Airplane:
    def __init__(self):
        self.wings = [Wing()]


DESIGN = SimpleNamespace(temperature_k=273., rho=1.29)
WARM = SimpleNamespace(temperature_k=293., rho=1.20)


class TrimModel:
    def __init__(self, avl, airplane, atmosphere, installation, *, drag_airplane, travel):
        self.airplane = airplane
        self.atmosphere = atmosphere

    def trim(self, speed, mass, cg, thrust, *, climb=False, guess=None):
        with _solver_call("trim"):
            if (os.environ.get(GAP) == "fast" and self.atmosphere.temperature_k == DESIGN.temperature_k
                    and speed == 18.):
                raise ValueError("AVL case missing")
            x_mm = 1000 * (cg[0] - ROOT_LE)
            pitch = -1. if speed < 18. else -5.
            margin = .07 + (106.8 - x_mm) * .005
            sample = dict(deflection_deg=pitch, static_margin=margin, speed_ms=speed, cg_xyz_m=cg,
                          aircraft_cl=.4, alpha_deg=2.)
            if climb:
                sample.update(climb_angle_deg=4., climb_rate_ms=1.5)
            return sample

    def coefficients(self, speed, cg, alpha, pitch, *, roll, helix, cl):
        with _solver_call("roll"):
            return dict(Cl=.01 * roll - helix, Cl_roll=0. if os.environ.get(GAP) == "roll" else .01)


class Power:
    reserve_energy_wh = 20.

    def operating_point(self, speed, atmosphere, *, auxiliary_power_w, required_thrust_n=None):
        return dict(violations=[], motor_thrusts_n=[2.], thrust_n=2., chemical_power_w=40.)


def ll_comparison(airplane, atmosphere, installation, sample, *, same_geometry, travel, ruled, meshes):
    strips, = meshes
    with _solver_call(f"ll {'full' if same_geometry else 'bare'} {strips}"):
        return dict(valid=True, geometry="full" if same_geometry else "bare", meshes=[dict(
            strips_per_interval=strips, valid=True, deflection_deg=sample["deflection_deg"] + .1 * strips,
            static_margin=sample["static_margin"],
        )])


def cruise_power(model, power, sample, auxiliary_power_w):
    with _solver_call("powered trim"):
        return {**sample, "power": dict(thrust_n=1., chemical_power_w=30.)}


class Study(_Study):
    """The production schedule with solver doubles in place of AVL and the lifting line."""

    def stall(self, day, atmosphere, masses):
        evidence = dict(v_stall_ms=7., critical_station="fixture", cl_at_first_section_stall=.9)
        self.stalls[day] = evidence
        self.stall_levels[day] = dict.fromkeys(_LEVELS, evidence)
        self.launch_speeds[day] = dict.fromkeys(_LEVELS, 8.4)

    def _precompute_stall(self, days):
        pass

    def tip_reynolds(self, day, atmosphere, speed):
        pass

    def cruise(self, day, case, model, mass, off, on):
        with _solver_call("cruise"):
            tag = f"{day} {case} cruise"
            # Production endurance rows hold the powered cruise sample itself.
            self.add("cruise_endurance", tag, dict(status="pass", reason="Fixture endurance", margin=1.,
                                                   trim=on, evidence_resolved=True))
            self.out.tracked["I24"][tag] = {"pitch_deg": on["deflection_deg"]}


def _avl(candidate, command):
    return SimpleNamespace(airplane=Airplane())


INSTALLATION = SimpleNamespace(kind="fixture installation")
PATCHES = {"FlyingWingAVL": _avl, "AVLTrimModel": TrimModel, "ll_comparison": ll_comparison,
           "_cruise_power": cruise_power}


def install(monkeypatch):
    """Install the doubles in this process for one test."""
    for name, double in PATCHES.items():
        monkeypatch.setattr(mvp_fw_study, name, double)
    monkeypatch.setattr(mvp_fw_study.ThrustInstallation, "from_motors", staticmethod(lambda motors: INSTALLATION))


def setup(*, finned=True):
    cases = {name: SimpleNamespace(placements={"battery": (x, 0., 0.)})
             for name, x in (("fore", .100), ("aft", .108))}
    quantities = dict(
        static_margin_window=dict(static_margin_min=.04, static_margin_max=.15, static_margin_band=.03),
        pitch_trim_throw=dict(elevon_throw=20., pitch_trim_band=2., trim_throw_max=.4),
        control_mixing_travel={}, helix_angle=dict(wingtip_helix_min=.07), throttle_trim_change={},
        hand_launch_screen=dict(launch_speed_max=12., thrust_to_weight_min=.3, climb_rate_min=.5),
        cruise_endurance={},
    )
    controls = {side: SimpleNamespace(positive_direction="trailing_edge_down",
                                      min_deflection_deg=-20., max_deflection_deg=20.)
                for side in ("elevon_left", "elevon_right")}

    def mass(case, *_):
        return SimpleNamespace(mass_kg=1., cg_xyz_m=(ROOT_LE + cases[case].placements["battery"][0], 0., 0.))

    return mvp_fw_study.HandLaunchSetup(
        candidate=SimpleNamespace(
            bare_airplane=Airplane(), fw_geometry=SimpleNamespace(fin_rows=(object(),) if finned else ()),
            manifest={"elevons": dict.fromkeys(controls, {"travel_deg": {"min": -20., "max": 20.}})},
        ),
        inputs=SimpleNamespace(cases=cases, control_travel=controls),
        mass=mass, mass_cases=tuple(cases), power=lambda _: Power(), power_ranges={}, power_gap=None,
        motors=(object(),), quantities=quantities, design_atmosphere=DESIGN, warm_atmosphere=WARM,
        study=dict(cruise_speed_ms=12., fast_speed_ms=18., climb_angle_max_deg=10., full_roll_deg=8.),
        launch_to_stall=1.2, avionics_power_w=SimpleNamespace(expected=0.),
    )


if multiprocessing.parent_process() is not None:
    for _name, _double in PATCHES.items():
        setattr(mvp_fw_study, _name, _double)
