"""Small, solver-free controls for public installation intake."""

from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase

from build import inventory
from installation import verify_installation
from preflight import REFERENCE, check_report


class InstallationTests(TestCase):
    records = json.loads(REFERENCE.read_bytes())["records"]

    def fixture(self, revision, root_te, pitch, motor_box, disc_sweep):
        pinned = deepcopy(self.records[revision])
        motor_id = "tmotor-mn2806-evo-650"
        prop_id = "aero-naut-camcarbon-z-10x6-folding"
        rotation = [0, pitch, 180]
        motor = dict(part_id="motor", catalog_id=motor_id, station_xyz_m=pinned["motor_xyz_m"][:],
                     thrust_point_xyz_m=pinned["thrust_point_xyz_m"][:], thrust_axis_xyz=pinned["thrust_axis_xyz"][:],
                     rotation_xyz_deg=rotation, envelope_x_bounds_m=motor_box)
        disc = dict(part_id="prop", catalog_id=prop_id, station_xyz_m=pinned["disc_xyz_m"][:],
                    axis_xyz=pinned["thrust_axis_xyz"][:], diameter_mm=254, rotation_xyz_deg=None,
                    geometry_basis="nominal zero-thickness disc", sweep_endpoints_xyz_m=None,
                    sweep_x_bounds_m=disc_sweep)
        screen = dict(pinned["interference"], method="root chord axial projection screen",
                      root_chord_x_bounds_m=[0, root_te])
        cutout = dict(state="unresolved", required_disc_clearance_mm=15,
                      basis="Actual motor envelope and swept-disc CAD with post-cut clearance",
                      motor_relief="check transformed motor envelope against wing skin and internal structure",
                      disc_relief="check full swept assembly against wing skin at the declared 15 mm post-cut clearance")
        observed = dict(model="uncut", W9="open", frame="geometry: x aft, y right, z up", cutout=cutout,
                        motor=motor, propeller_disc=disc, interference=screen)

        def row(catalog_id, **fields):
            return dict(catalog_id=catalog_id, **{f"{key}_{axis}": value for key, xyz in fields.items()
                                                 for axis, value in zip("xyz", xyz, strict=True)})

        parts = dict(motor=row(motor_id, station=motor["station_xyz_m"], rotation=rotation,
                               thrust_axis=motor["thrust_axis_xyz"], thrust_point=motor["thrust_point_xyz_m"]),
                     prop=row(prop_id, station=disc["station_xyz_m"], rotation=(None, None, None)))
        catalog = {motor_id: {"geometry_mm": {"envelope": {"min": [-10.2, -16.75, -16.75],
                                                          "max": [15.8, 16.75, 16.75]}}},
                   prop_id: {"diameter_in": 10}}
        return observed, pinned, SimpleNamespace(parts=parts, catalog=catalog, root_chord=(0, root_te))

    def forward(self):
        return self.fixture("b06-forward-pusher", .36400000858729237, 0, [.3279, .3539], [.376, .376])

    def tilted(self):
        return self.fixture("b19-inclined-thrust", .48000000863323267, 5, [.377500265079, .406321044612],
                            [.415808309419, .437945868077])

    def test_forward_b06_and_tilted_b19_keep_overlaps_eligible(self):
        for observed, pinned, model in (self.forward(), self.tilted()):
            with self.subTest(interference=observed["interference"]):
                verify_installation(observed, pinned, model)

    def test_swapped_stations_and_misreported_tilt_fail(self):
        observed, pinned, model = self.tilted()
        observed["motor"]["station_xyz_m"], observed["propeller_disc"]["station_xyz_m"] = (
            observed["propeller_disc"]["station_xyz_m"], observed["motor"]["station_xyz_m"])
        with self.assertRaisesRegex(ValueError, "registered installation motor_xyz_m differs"):
            verify_installation(observed, pinned, model)

        observed, pinned, model = self.tilted()
        observed["propeller_disc"]["axis_xyz"] = self.forward()[0]["propeller_disc"]["axis_xyz"]
        with self.assertRaisesRegex(ValueError, "disc axis"):
            verify_installation(observed, pinned, model)

    def test_independent_geometry_rejects_changed_report_and_reference(self):
        observed, pinned, model = self.forward()
        observed["interference"]["disc"] = pinned["interference"]["disc"] = "possible_overlap"
        with self.assertRaisesRegex(ValueError, "disc interference differs"):
            verify_installation(observed, pinned, model)

    def test_missing_and_changed_geometry_or_relief_fail(self):
        for section, key in (("motor", "envelope_x_bounds_m"), ("propeller_disc", "axis_xyz"),
                             ("propeller_disc", "sweep_endpoints_xyz_m"), ("cutout", "disc_relief")):
            with self.subTest(missing=key):
                observed, pinned, model = self.tilted()
                del observed[section][key]
                with self.assertRaisesRegex(KeyError, key):
                    verify_installation(observed, pinned, model)

        for section, key, value in (("propeller_disc", "diameter_mm", 250),
                                     ("propeller_disc", "sweep_x_bounds_m", [.42, .43]),
                                     ("interference", "root_chord_x_bounds_m", [0, .42]),
                                     ("cutout", "motor_relief", "cleared")):
            with self.subTest(changed=key):
                observed, pinned, model = self.tilted()
                observed[section][key] = value
                with self.assertRaises(ValueError):
                    verify_installation(observed, pinned, model)

    def test_normal_intake_rejects_conflicting_or_unregistered_frame(self):
        recipe = next(row for row in inventory()["challenges"] if row["id"] == "b06-forward-pusher")
        observed, pinned, _ = self.forward()
        report = {"preview": {"cases": [{"case_id": name, "gap": None} for name in recipe["states"]]},
                  "mission": {"reference": {"coordinates": "geometry: x forward, y right, z up"},
                              "installation": observed}}
        with self.assertRaisesRegex(ValueError, "mission reference frame differs"):
            check_report(Path(recipe["id"]), recipe, report, pinned)

        observed["frame"] = report["mission"]["reference"]["coordinates"]
        with self.assertRaisesRegex(ValueError, "mission reference frame differs"):
            check_report(Path(recipe["id"]), recipe, report, pinned)

    def test_controlled_rejections_remain_bound_on_normal_intake(self):
        for recipe in inventory()["challenges"]:
            if "reject" in recipe:
                revision = recipe["id"]
                pinned = self.records[revision]
                expected = {"rejected": pinned["rejected"]}
                with self.subTest(revision=revision):
                    self.assertEqual(check_report(Path(revision), recipe, expected, pinned), expected)
                    with self.assertRaisesRegex(ValueError, "registered rejection differs"):
                        check_report(Path(revision), recipe, {"rejected": pinned["rejected"] + " changed"}, pinned)
