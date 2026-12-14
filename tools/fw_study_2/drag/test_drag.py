from tools.fw_study_2.drag.run import classify, matched, selection, target_directions


def test_missing_fit_support_and_joint_contour_solver_change_are_explicit():
    assert classify(.02, None, .019) == "unresolved_missing_support"
    assert classify(.02, .016, .021) == "unresolved_geometry_sensitive"
    assert classify(.02, .016, .021, solver="NeuralFoil") == "unresolved_model_and_representation_contrast"


def test_selection_is_independent_of_measured_drag_and_uses_inclusive_target():
    assert selection(.3, {"predicted_cd": .01}) == "target_band"
    assert selection(.5, {"predicted_cd": .01}) == "target_band"
    assert selection(.7, {"predicted_cd": .02}, deflected=True) == "deflected"
    assert selection(.7, {}) == "missing_confidence_qualified_bracket"
    assert selection(.7, {"predicted_cd": .02}) == "neuralfoil"
    assert target_directions(-2.) == ("negative",)
    assert target_directions(.1) == ("positive", "negative")


def test_matched_lift_does_not_bridge_a_missing_angle():
    rows = {0.: {"cl": 0., "cd": .03}, .25: {"cl": .2, "cd": .04}, .75: {"cl": .6, "cd": .05}}
    assert matched(.1, rows)["predicted_cd"] == .035
    assert not matched(.4, rows)



def test_common_frame_keeps_the_physical_zero_and_nominal_force_basis():
    import aerosandbox as asb
    import numpy as np

    from tools.fw_study_2.drag.frames import FoilFrame

    source = asb.Airfoil("naca2412").rotate(angle=np.radians(.631)).scale(scale_x=1.1, scale_y=1.1)
    frame = FoilFrame.from_foil(source)
    assert frame.angles(np.array([0.]))[0] == round(frame.rotation, 3)
    assert abs(frame.rotation) > .5
    assert frame.reynolds(100_000) == int(np.rint(100_000 / frame.scale))
    assert frame.to_nominal(dict(cl=.4, cd=.02))["cd"] == .02 / frame.scale
