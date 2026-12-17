"""Independent axial installation screen for the registered public M8 variants."""

from itertools import product
from math import hypot

from tools.fw_m8.mass import ZERO, _station, _turn
from tools.fw_m8.physics import close, require, vector


def registered_fields(installation):
    motor = installation["motor"]
    return dict(
        motor_xyz_m=motor["station_xyz_m"],
        thrust_point_xyz_m=motor["thrust_point_xyz_m"],
        thrust_axis_xyz=motor["thrust_axis_xyz"],
        disc_xyz_m=installation["propeller_disc"]["station_xyz_m"],
        interference={key: installation["interference"][key] for key in ("motor", "disc")},
        W9=installation["W9"],
        clearance_required_mm=installation["cutout"]["required_disc_clearance_mm"],
    )


def _compare_vector(actual, expected, label):
    require(isinstance(actual, (list, tuple)) and len(actual) == len(expected)
            and all(type(value) in (int, float) for value in actual), f"invalid {label}")
    vector(actual, expected, label)


def _classification(bounds, root):
    return ("possible_overlap" if max(bounds[0], root[0]) <= min(bounds[1], root[1])
            else "separate_at_root_chord")


def verify_installation(installation, reference, model):
    """Check the pinned M7 installation fields using the verified public mass inputs."""
    for key, observed in registered_fields(installation).items():
        require(observed == reference[key], f"registered installation {key} differs")

    cutout = installation["cutout"]
    require((installation["model"], installation["W9"], cutout["state"], cutout["required_disc_clearance_mm"])
            == ("uncut", "open", "unresolved", 15), "W9 or the uncut installation contract changed")
    require(installation["frame"] == reference["reference"]["coordinates"], "installation frame differs")
    require(cutout["basis"] == "Actual motor envelope and swept-disc CAD with post-cut clearance",
            "cutout CAD basis differs")
    require(cutout["motor_relief"] == "check transformed motor envelope against wing skin and internal structure",
            "unresolved motor relief differs")
    require(cutout["disc_relief"] == "check full swept assembly against wing skin at the declared 15 mm post-cut clearance",
            "unresolved disc relief differs")

    motor, disc = installation["motor"], installation["propeller_disc"]
    for part_id, component in (("motor", motor), ("prop", disc)):
        part = model.parts[part_id]
        require((component["part_id"], component["catalog_id"]) == (part_id, part["catalog_id"]),
                f"{part_id} installation identity differs")
        _compare_vector(component["station_xyz_m"], _station(part, "station"), f"{part_id} station")
        rotation = _station(part, "rotation")
        if rotation is None:
            require(component["rotation_xyz_deg"] is None, f"{part_id} rotation differs")
        else:
            _compare_vector(component["rotation_xyz_deg"], rotation, f"{part_id} rotation")

    motor_part, prop_part = model.parts["motor"], model.parts["prop"]
    thrust_axis = _station(motor_part, "thrust_axis")
    _compare_vector(motor["thrust_point_xyz_m"], _station(motor_part, "thrust_point"), "thrust point")
    _compare_vector(motor["thrust_axis_xyz"], thrust_axis, "thrust axis")
    _compare_vector(disc["axis_xyz"], thrust_axis, "disc axis")

    prop = model.catalog[prop_part["catalog_id"]]
    require(not prop.get("geometry_mm") and disc["geometry_basis"] == "nominal zero-thickness disc"
            and disc["sweep_endpoints_xyz_m"] is None, "nominal disc geometry basis differs")
    diameter = 25.4 * prop["diameter_in"]
    require(type(disc["diameter_mm"]) in (int, float), "invalid disc diameter")
    close(disc["diameter_mm"], diameter, "disc diameter")
    disc_x = _station(prop_part, "station")[0]
    radial_x = diameter / 2000 * hypot(*thrust_axis[1:])
    sweep = (disc_x - radial_x, disc_x + radial_x)
    _compare_vector(disc["sweep_x_bounds_m"], sweep, "disc sweep projection")

    envelope = model.catalog[motor_part["catalog_id"]]["geometry_mm"]["envelope"]
    motor_x = _station(motor_part, "station")[0]
    rotation = _station(motor_part, "rotation") or ZERO
    offsets = [_turn(corner, rotation)[0] / 1000
               for corner in product(*zip(envelope["min"], envelope["max"], strict=True))]
    box = (motor_x + min(offsets), motor_x + max(offsets))
    _compare_vector(motor["envelope_x_bounds_m"], box, "motor envelope projection")

    screen = installation["interference"]
    require(screen["method"] == "root chord axial projection screen", "interference screen method differs")
    _compare_vector(screen["root_chord_x_bounds_m"], model.root_chord, "root chord projection")
    for key, bounds in (("motor", box), ("disc", sweep)):
        require(screen[key] == _classification(bounds, model.root_chord), f"{key} interference differs")
