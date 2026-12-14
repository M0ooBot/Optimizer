"""Targeted mutations for the offline M3 balance audit."""

from copy import deepcopy
import unittest

from tools.fw_m3_balance_audit import (
    Checks, audit_claim, audit_roll, bind_roll_basis, power_load, run_roll_basis,
)


class TestBalanceAudit(unittest.TestCase):
    def test_wrong_thrust_moment_sign_is_detected(self):
        state = dict(thrust_n=2., thrust_body_n=[2., 0., 0.],
                     thrust_moment_body_nm=[0., -.02, 0.])
        installation = dict(thrust_axis=[-1., 0., 0.], thrust_point_xyz_m=[.5, 0., .01])
        check = Checks()
        power_load(check, state, installation, [.3, 0., 0.], 8.)
        self.assertEqual(check.issues, [])

        mutated = deepcopy(state)
        mutated["thrust_moment_body_nm"][1] *= -1
        check = Checks()
        power_load(check, mutated, installation, [.3, 0., 0.], 8.)
        self.assertEqual(check.issues, ["thrust about CG Nm[1]"])

    def test_declared_full_thrust_excess_is_not_steady_climb(self):
        state = dict(status="supported", thrust_n=3., power={"violations": []},
                     gamma_deg=15., climb_rate_m_s=None)
        row = dict(mode="full", state=state, checks={}, condition=dict(
            climb_path_limit_deg=15., climb_target_m_s=1.5))
        observation = dict(normal_n=0., pitch_nm=0., axial_n=.3, climb_from_path_m_s=2.59)
        check = Checks()
        self.assertEqual(audit_claim(check, row, observation), "held path with axial excess")
        self.assertEqual(check.issues, [])

        check = Checks()
        mutated = deepcopy(row)
        mutated["mode"] = "steady"
        mutated["state"]["climb_rate_m_s"] = 2.59
        audit_claim(check, mutated, observation)
        self.assertEqual(check.issues, ["accepted axial residual N"])

    def test_rolling_at_wrong_sign_is_detected(self):
        state = dict(status="supported", helix=-.07, sign=-1, pitch_deg=0., band_offset_deg=0.,
                     diagnostic_common_roll_deg=10., available_roll_range_deg=[-10., 10.],
                     attempts=[], parent_lift_n=8., required_roll_deg=5., roll_residual=0.,
                     travel_margin_deg=5.)
        parent = dict(lift_n=8., pitch_command_deg=0.)
        probes = [
            dict(lift_n=8., pitch_command_deg=0., roll_command_deg=0., helix=-.07, roll_coefficient=.1),
            dict(lift_n=8., pitch_command_deg=0., roll_command_deg=5., helix=-.07, roll_coefficient=0.),
        ]
        stops = {"left": [-20., 20.], "right": [-20., 20.]}
        check = Checks()
        audit_roll(check, state, probes, parent, stops)
        self.assertEqual(check.issues, [])

        mutated = deepcopy(probes)
        mutated[-1]["helix"] *= -1
        check = Checks()
        audit_roll(check, state, mutated, parent, stops)
        self.assertEqual(check.issues, ["native signed helix"])


    def test_no_bracket_uses_reconstructed_signed_stops(self):
        state = dict(status="supported", helix=-.07, sign=-1, pitch_deg=2., band_offset_deg=0.,
                     diagnostic_common_roll_deg=8., available_roll_range_deg=[-3., 6.],
                     parent_lift_n=8., endpoint_residuals=[.2, .01], travel_margin_deg=-.5)
        parent = dict(lift_n=8., pitch_command_deg=2.)
        probes = [dict(lift_n=8., pitch_command_deg=2., roll_command_deg=command, helix=-.07,
                       roll_coefficient=coefficient, roll_control_per_deg=-.02)
                  for command, coefficient in ((0., .1), (-3., .2), (6., .01))]
        stops = {"left": [-4., 5.], "right": [-3., 9.]}
        check = Checks()
        audit_roll(check, state, probes, parent, stops)
        self.assertEqual(check.issues, [])

        mutated = deepcopy(state)
        mutated.update(available_roll_range_deg=[-4., 7.], travel_margin_deg=-1.)
        check = Checks()
        audit_roll(check, mutated, probes, parent, stops)
        self.assertCountEqual(check.issues, [
            "signed roll range degrees[0]", "signed roll range degrees[1]",
            "no-bracket extrapolated travel margin degrees",
        ])

    def test_empty_signed_interval_has_a_checked_margin_without_probes(self):
        state = dict(status="supported", helix=-.07, sign=-1, pitch_deg=9., band_offset_deg=0.,
                     diagnostic_common_roll_deg=8., available_roll_range_deg=[4., 0.],
                     parent_lift_n=8., travel_margin_deg=-4., parent_supported=True, assessment="fail")
        parent = dict(lift_n=8., pitch_command_deg=9., status="supported")
        stops = {"left": [-4., 5.], "right": [-3., 9.]}
        check = Checks()
        audit_roll(check, state, [], parent, stops)
        self.assertEqual(check.issues, [])

        mutated = deepcopy(state)
        mutated.update(available_roll_range_deg=[3., 0.], travel_margin_deg=-3.)
        check = Checks()
        audit_roll(check, mutated, [], parent, stops)
        self.assertCountEqual(check.issues, [
            "signed roll range degrees[0]", "empty signed roll interval margin degrees",
        ])


    def test_coherent_roll_case_alteration_disagrees_with_run_basis(self):
        row = dict(id="launch.roll.minus.high", edge="high", parent="launch", sign=-1, execution="dispatched")
        basis = (2., .07, 16.)
        state = dict(sign=-1, band_offset_deg=2., diagnostic_common_roll_deg=16., helix=-.07,
                     available_roll_range_deg=[-16., 16.])
        check = Checks()
        bind_roll_basis(check, dict(row, state=state), row, basis)
        self.assertEqual(check.issues, [])

        # The full case's cap, pitch and signed helix can move together without evading the run guard.
        altered = dict(state, band_offset_deg=1., diagnostic_common_roll_deg=15., helix=-.06,
                       available_roll_range_deg=[-15., 15.])
        check = Checks()
        bind_roll_basis(check, dict(row, state=altered), row, basis)
        self.assertCountEqual(check.issues, [
            "roll setting pitch offset matches mission band", "roll setting cap matches mission run",
            "roll setting helix matches signed mission target",
        ])

        check = Checks()
        early_exit = dict(sign=1, band_offset_deg=1., diagnostic_common_roll_deg=15.)
        bind_roll_basis(check, dict(row, state=early_exit), row, basis)
        self.assertCountEqual(check.issues, [
            "roll setting sign matches roster", "roll setting pitch offset matches mission band",
            "roll setting cap matches mission run",
        ])

    def test_coherent_report_cap_and_local_travel_alteration(self):
        roll = dict(common_roll_deg=None, diagnostic_roll_deg=16., local_travel_deg={"launch": 16.})
        report = dict(requirements={"W4": roll})
        quantities = dict(pitch_trim_throw={"pitch_trim_band": 2.}, helix_angle={"wingtip_helix_min": .07})
        records = {"launch": dict(w4_nominal=True, phase="launch", primary=True,
                                  state=dict(status="supported", elevator_deg=-2.))}
        stops = {"left": [-20., 20.], "right": [-20., 20.]}
        check = Checks()
        self.assertEqual(run_roll_basis(check, report, quantities, records, stops), (2., .07, 16.))
        self.assertEqual(check.issues, [])
        roll.update(diagnostic_roll_deg=15., local_travel_deg={"launch": 15.})
        check = Checks()
        run_roll_basis(check, report, quantities, records, stops)
        self.assertCountEqual(check.issues, [
            "W4 local travel degrees for launch", "W4 run diagnostic cap degrees",
        ])


    def test_roll_without_a_decision_rejects_fabricated_results(self):
        check = Checks()
        audit_roll(check, dict(status="unresolved", travel_margin_deg=1.), [], None, {})
        self.assertEqual(check.issues, ["roll evidence requires a signed interval"])

        stops = {"left": [-20., 20.], "right": [-20., 20.]}
        parent = dict(lift_n=8., pitch_command_deg=0., status="supported")
        state = dict(status="unresolved", helix=-.07, sign=-1, pitch_deg=0., band_offset_deg=0.,
                     diagnostic_common_roll_deg=10., available_roll_range_deg=[-10., 10.],
                     parent_lift_n=8., roll_residual=.001, travel_margin_deg=1.)
        check = Checks()
        audit_roll(check, state, [], parent, stops)
        self.assertEqual(check.issues, ["roll without a decision has no margin or residual"])

        empty = dict(state, status="supported", pitch_deg=21., available_roll_range_deg=[1., -1.],
                     parent_supported=False, assessment="unresolved", travel_margin_deg=-2.,
                     endpoint_residuals=[.01, .02])
        parent.update(pitch_command_deg=21., status="unresolved")
        check = Checks()
        audit_roll(check, empty, [], parent, stops)
        self.assertEqual(check.issues, ["empty signed roll interval cannot have probes or a solution"])

    def test_resolved_w4_needs_supported_day_and_stall_speed(self):
        common = dict(assessment="pass", common_roll_deg=16., diagnostic_roll_deg=16.,
                      local_travel_deg={"launch": 16.})
        report = dict(requirements={"W4": common}, day_guards={})
        quantities = dict(pitch_trim_throw={"pitch_trim_band": 2.})
        records = {"launch": dict(w4_nominal=True, phase="launch", primary=True,
                                  state=dict(status="supported", elevator_deg=-2.),
                                  condition=dict(day="warm", mass_case="expected", speed_m_s=8.))}
        stops = {"left": [-20., 20.], "right": [-20., 20.]}
        check = Checks()
        run_roll_basis(check, report, quantities, records, stops)
        self.assertCountEqual(check.issues, [
            "W4 supported day and mass roster for launch", "W4 nominal row eligible for launch",
        ])

        report["day_guards"]["warm"] = dict(status="supported", levels={
            level: dict(status="supported", sample=dict(stall_speed_m_s=7.5))
            for level in ("low", "expected", "high")
        })
        check = Checks()
        run_roll_basis(check, report, quantities, records, stops)
        self.assertEqual(check.issues, [])


if __name__ == "__main__":
    unittest.main()
