from dataclasses import replace

import aerosandbox as asb
import numpy as np
import pytest

from planeopt.wingbuilder import Section, build_airplane, build_wing, study_to_geometry


PROFILE = ((1, 0), (.5, .08), (0, 0), (.5, -.04), (1, 0))


def section(outboard=0, up=0, aft=0, chord=200, twist_deg=0, hinge=None):
    angle = np.radians(twist_deg)
    return Section(
        (-outboard, up, -aft),
        chord,
        (0, -np.sin(angle), -np.cos(angle)),
        (0, np.cos(angle), -np.sin(angle)),
        PROFILE,
        hinge,
    )


def test_plain_taper_preserves_placement_twist_and_profile():
    root = section()
    tip = section(outboard=600, aft=35, chord=125, twist_deg=-4)
    wing = build_wing("wing", [root, tip], control_name="aileron", symmetric_control=False)

    np.testing.assert_allclose(wing.xsecs[1].xyz_le, [.035, .6, 0])
    assert wing.xsecs[1].twist == pytest.approx(-4)
    assert wing.xsecs[1].chord == pytest.approx(.125)
    np.testing.assert_array_equal(wing.xsecs[1].airfoil.coordinates, PROFILE)
    for index, frame in enumerate((root, tip)):
        source_point = frame.skin_mm(np.array([[.5, .08]]))[0]
        np.testing.assert_allclose(
            wing._compute_xyz_of_WingXSec(index, .5, .08),
            study_to_geometry(source_point),
            atol=1e-12,
        )


def test_curled_tip_is_one_continuous_wing_with_span_limited_controls():
    wing_rows = [
        section(),
        section(270, hinge=.72),
        section(400, hinge=.71),
        section(510),
        section(526, up=47),
        section(597, up=107, chord=50),
    ]
    tail_rows = [
        section(aft=700),
        section(30, aft=700, hinge=.70),
        section(210, aft=700),
        section(235, aft=700),
    ]
    plane = build_airplane("geometry test", wing_rows, tail_rows)
    wing, tail = plane.wings

    assert wing.symmetric and tail.symmetric
    assert len(wing.xsecs) == len(wing_rows)
    assert [len(s.control_surfaces) for s in wing.xsecs] == [0, 1, 1, 0, 0, 0]
    assert [len(s.control_surfaces) for s in tail.xsecs] == [0, 1, 0, 0]
    ailerons = [x.control_surfaces[0] for x in wing.xsecs[1:3]]
    assert all(a.name == "aileron" and not a.symmetric for a in ailerons)
    assert [a.hinge_point for a in ailerons] == pytest.approx([.72, .71])
    assert tail.xsecs[1].control_surfaces[0].symmetric

    # The native solver takes the inboard section controls for each panel.
    ll = asb.LiftingLine(airplane=plane, op_point=asb.OperatingPoint(velocity=12),
                         spanwise_resolution=1)
    ll.run()
    wing_right = ll.control_surfaces[:len(wing_rows) - 1]
    assert [bool(controls) for controls in wing_right] == [False, True, True, False, False]
    controlled_intervals = [(start.xyz_le[1], end.xyz_le[1])
                            for start, end, controls in zip(wing.xsecs[:-1], wing.xsecs[1:],
                                                            wing_right, strict=True) if controls]
    np.testing.assert_allclose(controlled_intervals, [(.27, .4), (.4, .51)])


def test_rejects_noncentreline_root_and_outside_hinge():
    options = dict(control_name="aileron", symmetric_control=False)
    with pytest.raises(ValueError, match="centreline"):
        build_wing("wing", [section(1), section(600)], **options)
    with pytest.raises(ValueError, match="Hinge fraction"):
        build_wing("wing", [section(), replace(section(600), hinge_fraction=1.05)], **options)
