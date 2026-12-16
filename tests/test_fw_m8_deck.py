import gzip
import tarfile
from zipfile import ZipFile

import pytest

from tools.fw_m8.deck import Commands, build_deck, check_commands, check_geometry
from tools.fw_m8.mass import reconstruct_model
from tools.fw_m8.physics import M3, M4, M4_SHA256, bare_capture, digest, read_public_mission
from test_fw_m8_mass import b06, b19


def _archive_deck(native, archive):
    return {name: archive.extractfile(f"./{name}").read() for name in native
            if name == "airplane.avl" or name.startswith("airplane.avl.af")}


def _m3_attempt(receipt, case_id, attempt_id, *, include_foil=False):
    blobs = receipt["evidence"][case_id]["attempts"][str(attempt_id)]["native"]
    result = {}
    names = {"airplane.avl", "commands.txt"}
    if include_foil:
        names |= {name for name in blobs if name.startswith("airplane.avl.af")}
    for name in sorted(names):
        key = blobs[name]
        with ZipFile(M3 / receipt["blob_index"][key]) as package:
            result[name] = digest(gzip.decompress(package.read(key)), key, name)
    return result


@pytest.fixture(scope="module")
def bare(b19):
    source, _ = b19
    deck = build_deck(*source, reference_xyz_m=(0, 0, 0), fins=False)
    digest(M4.read_bytes(), M4_SHA256, "M4 native deck archive")
    with tarfile.open(M4) as archive:
        native = _archive_deck((name.removeprefix("./") for name in archive.getnames()), archive)
    return deck, native


def test_b19_bare_lattice_against_m4_native_archive(bare):
    deck, native = bare
    result = check_geometry(deck, native)
    assert result["sections"] == 286
    assert result["strips"] == 308
    assert result["maximum_profile_point_error_chords"] < 2e-5
    generic, _ = bare_capture()
    check_commands(generic["commands.txt"], Commands(9.649435416203673, 1.1828451563007547,
                                                     0, alpha_deg=4, pitch_deg=0))


def test_b19_finned_deck_and_cruise_moment_reference(b19):
    source, receipt = b19
    case_id = "warm-high.cruise.pack_aft.off"
    row = receipt["mission_result"]["records"][case_id]
    state_id = row["state"]["state_id"]
    native = _m3_attempt(receipt, case_id, state_id, include_foil=True)
    model = reconstruct_model(*source)
    installed = model.evaluate("pack_aft", "high")
    reference = row["condition"]["cg_xyz_m"]
    deck = build_deck(*source, reference_xyz_m=reference, reference_cg=installed["cg_xyz_m"], fins=True)
    result = check_geometry(deck, native)
    assert result["sections"] == 382
    assert result["strips"] == 380
    declaration = read_public_mission()
    context, = [context for context in declaration["variations"] if context["id"] == row["context"]]
    speed = declaration["cruise"]["speed_m_s"]
    density = context["atmosphere"]["density_kg_m3"]
    q = density * speed**2 / 2
    target = installed["mass_kg"] * 9.80665 / (q * deck.dimensions[0])
    check_commands(native["commands.txt"], Commands(speed, density, 0, lift_coefficient=target, pitch_coefficient=0))


def test_b06_finned_geometry_exports_complete_stock_style_deck(b06):
    source, _ = b06
    mass = reconstruct_model(*source).evaluate("pack_forward")
    deck = build_deck(*source, reference_xyz_m=mass["cg_xyz_m"], fins=True)
    assert deck.strips >= 2 * (len(deck.surfaces[0].sections) - 1)
    files = deck.files()
    result = check_geometry(deck, files, profile_limit=1e-10, profile_match="independent")
    assert result["sections"] == 264
    assert result["strips"] == deck.strips
    assert deck.surfaces[0].hinge_axis[1] > 0
    assert deck.surfaces[0].roll_gain == -deck.surfaces[1].roll_gain
    request = Commands(12, 1.18, -.5, helix=.07, lift_coefficient=.60, pitch_deg=3)
    check_commands(request.script(), request)
    with pytest.raises(ValueError, match="unrecognized native command"):
        check_commands(request.script().replace(b"\nx\n", b"\nre 0.3 0 0\nx\n"), request)


def test_signed_roll_command_mapping_in_real_m3_native_decks(b19):
    _, receipt = b19
    mission = read_public_mission()
    for sign, direction, attempt in ((-1, "minus", 51), (1, "plus", 47)):
        case_id = f"warm-expected.launch.established.off.roll.{direction}.nominal"
        selected = receipt["mission_result"]["records"][case_id]
        parent = receipt["mission_result"]["records"][selected["parent"]]
        native = _m3_attempt(receipt, case_id, attempt)
        speed = next(point["speed_m_s"] for point in mission["launch"] if point["id"] == "established")
        request = Commands(speed, mission["primary"]["atmosphere"]["density_kg_m3"],
                           selected["state"]["required_roll_deg"], helix=sign * .07,
                           lift_coefficient=round(parent["state"]["loads"]["totals"]["coefficients"]["CLtot"], 5),
                           pitch_deg=parent["state"]["elevator_deg"])
        check_commands(native["commands.txt"], request)
        assert request.roll_deg * request.helix < 0
        with pytest.raises(ValueError, match="signed command"):
            check_commands(native["commands.txt"].replace(b"r r -0.07", b"r r 0.07") if sign < 0 else
                           native["commands.txt"].replace(b"r r 0.07", b"r r -0.07"), request)


@pytest.mark.parametrize("fault", ["chord", "panels", "hinge", "airfoil", "reference", "hidden-angle"])
def test_archived_geometry_faults_fail_with_same_inventory(bare, fault):
    deck, native = bare
    files = dict(native)
    text = native["airplane.avl"].decode("ascii")
    if fault == "chord":
        text = text.replace("0.48000001", "0.48050001", 1)
        match = "section chord"
    elif fault == "panels":
        text = text.replace("1   0\n\nAFIL", "2   0\n\nAFIL", 1)
        match = "panel count"
    elif fault == "hinge":
        text = text.replace("roll -1 ", "roll 1 ", 1)
        match = "roll control"
    elif fault == "hidden-angle":
        text = text.replace("SECTION", "ANGLE\n3\nSECTION", 1)
        match = "unexpected native surface cards"
    elif fault == "reference":
        text = text.replace("#Xref    Yref    Zref\n0.0 0.0 0.0", "#Xref    Yref    Zref\n0.01 0.0 0.0", 1)
        match = "moment reference"
    else:
        files["airplane.avl.af0"] = files["airplane.avl.af142"]
        match = "section profile"
    files["airplane.avl"] = text.encode("ascii")
    with pytest.raises(ValueError, match=match):
        check_geometry(deck, files)


@pytest.mark.parametrize(("fault", "pattern"), [
    ("premature solution", "phases are out of order"),
    ("premature quit", "quits before execution"),
    ("nan initializer", "nonfinite"),
    ("overwriting initializer", "overwrites trim command"),
    ("premature output", "output requested before"),
])
def test_native_commands_apply_to_executed_case(fault, pattern):
    requested = Commands(12, 1.18, -.5, helix=.07, lift_coefficient=.60, pitch_deg=3)
    lines = requested.script().decode("ascii").splitlines()
    if fault == "premature solution":
        lines.remove("x")
        lines.insert(lines.index("oper") + 1, "x")
    elif fault == "premature quit":
        lines.remove("quit")
        lines.insert(lines.index("x"), "quit")
    elif fault == "nan initializer":
        index = next(i for i, line in enumerate(lines) if line.startswith("a a "))
        lines[index] = "a a nan"
    elif fault == "overwriting initializer":
        index = next(i for i, line in enumerate(lines) if line.startswith("a a "))
        guess = lines.pop(index)
        i = next(i for i, line in enumerate(lines) if line.startswith("a c "))
        lines.insert(i + 1, guess)
    else:
        lines.remove("ft totals.txt")
        lines.insert(lines.index("x"), "ft totals.txt")
    with pytest.raises(ValueError, match=pattern):
        check_commands(("\n".join(lines) + "\n").encode("ascii"), requested)
