import unittest

from tools.fw_study_1.controls.run import CG, WEIGHT, ThrustInstallation, hypothesized_balance, pack_commands, sweep_commands
from tools.fw_study_1.controls.probe import attached_over_panels, commands_at

import numpy as np


class GeometryAndBalanceTests(unittest.TestCase):
    def test_command_masks_keep_left_and_right_signs(self):
        station = np.array([-.5,-.3,0,.3,.5])
        active = np.array([False,True,False,True,False])
        np.testing.assert_array_equal(commands_at(station,active,5,-5),[0,5,0,-5,0])

    def test_mixed_command_travel_at_and_near_each_stop(self):
        for trim in (-20, -19.5, -8, 0, 9, 18, 20):
            with self.subTest(trim=trim):
                cases = list(sweep_commands(trim))
                controls = np.array([pack_commands(pitch, roll) for pitch, roll, *_ in cases])
                self.assertGreater(len(controls),0)
                self.assertLessEqual(np.abs(controls).max(),20+1e-12)
                self.assertAlmostEqual(np.abs(controls).max(),20)

    def test_boundaries_count_once_and_add_to_native_total(self):
        boundary_force = np.arange(9,dtype=float).reshape((3,3))
        combined = attached_over_panels(boundary_force)
        np.testing.assert_array_equal(combined[0],boundary_force[0]+.5*boundary_force[1])
        np.testing.assert_array_equal(combined.sum(axis=0),boundary_force.sum(axis=0))

    def test_installed_datum_and_negative_pitch_thrust_moment(self):
        load = ThrustInstallation.from_motors([((-1.,0.,0.),(.427,0.,.016))])
        air = dict(drag_n=.54,lift_n=WEIGHT,pitch_nm=0.,alpha_deg=6.)
        balance = hypothesized_balance(air,load)
        self.assertAlmostEqual(balance["axial_residual_n"],0.)
        self.assertGreater(balance["vertical_residual_n"],0.)
        self.assertAlmostEqual(balance["pitch_residual_nm"],-(.016-CG[2])*balance["thrust_required_n"])
