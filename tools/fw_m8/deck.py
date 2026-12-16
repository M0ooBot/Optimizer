"""Independently assemble and inspect public light-export AVL geometry decks."""

from bisect import bisect_right
from dataclasses import dataclass
import json
from math import atan2, cos, degrees, dist, fsum, hypot, isfinite, pi, sin
import re

from tools.fw_m8.mass import (
    _cross, _dot, _geometry, _hinge_fractions, _sub, _sum, _times, reconstruct_model,
)
from tools.fw_m8.physics import close, require, vector


CHORDWISE_PANELS = 12
NOMINAL_HALF_STRIPS = 40
PROFILE_POINTS = 50


def _unit(value):
    norm = hypot(*value)
    require(norm > 0, "degenerate AVL local geometry direction")
    return _times(value, 1 / norm)


def _local_spans(points):
    return [_unit((0, b[1] - a[1], b[2] - a[2])) for a, b in zip(points, points[1:])]


def _frame(spans, i):
    if i == 0:
        return spans[0]
    if i == len(spans):
        return spans[-1]
    return _unit(_sum(spans[i - 1], spans[i]))


def _lookup(points, t):
    at = bisect_right(points, (t, float("inf")))
    if at == 0:
        return points[0][1]
    if at == len(points):
        return points[-1][1]
    (a, y), (b, z) = points[at - 1:at + 1]
    return y + (z - y) * (t - a) / (b - a)


def _foil_sides(profile):
    leading = min(range(len(profile)), key=lambda i: profile[i][0])
    require(1 < leading < len(profile) - 2, "nonstandard export airfoil coordinates")
    upper = list(reversed(profile[:leading + 1]))
    lower = list(profile[leading:])
    require(all(a[0] <= b[0] for side in (upper, lower) for a, b in zip(side, side[1:])),
            "nonmonotonic export airfoil branch")
    return upper, lower


def _thickness(profile):
    upper, lower = _foil_sides(profile)
    return max(_lookup(upper, i / 100) - _lookup(lower, i / 100) for i in range(101))


def _resample(profile):
    """Cosine-spaced samples of the original polyline in arc length."""
    upper, lower = _foil_sides(profile)
    result = []
    for side in (list(reversed(upper)), lower):
        lengths = [0.0]
        for start, stop in zip(side, side[1:]):
            increment = dist(start, stop)
            require(increment > 0, "duplicate airfoil point")
            lengths.append(lengths[-1] + increment)
        x, y = zip(*side, strict=True)
        x_points, y_points = list(zip(lengths, x, strict=True)), list(zip(lengths, y, strict=True))
        resampled = []
        for j in range(PROFILE_POINTS):
            t = lengths[-1] * (1 - cos(pi * j / (PROFILE_POINTS - 1))) / 2
            resampled.append((_lookup(x_points, t), _lookup(y_points, t)))
        result.extend(resampled if not result else resampled[1:])
    return tuple(result)


@dataclass(frozen=True)
class Section:
    leading_edge_m: tuple
    chord_m: float
    incidence_deg: float
    span_panels: int
    span_spacing: int
    hinge_fraction: float | None
    profile: tuple
    lift_curve_factor: float


@dataclass(frozen=True)
class Surface:
    name: str
    sections: tuple[Section, ...]
    hinge_axis: tuple
    roll_gain: int


@dataclass(frozen=True)
class Deck:
    revision: str
    dimensions: tuple
    reference_xyz_m: tuple
    surfaces: tuple[Surface, ...]
    chordwise: int
    sections_sha256: str

    @property
    def strips(self):
        return sum(section.span_panels for surface in self.surfaces for section in surface.sections[:-1])

    def files(self):
        """Render an independent deck and AVL-compatible foil sidecars in memory."""
        result = {}
        lines = [self.revision, "0", "0 0 0", _numbers(self.dimensions), _numbers(self.reference_xyz_m), "0"]
        for surface in self.surfaces:
            lines.extend(("SURFACE", surface.name, f"{self.chordwise} 1", "COMPONENT", "1", "CDCL", "0 0 0 0 0 0"))
            for section in surface.sections:
                file = f"airplane.avl.af{len(result)}"
                seal = (*section.leading_edge_m, section.chord_m, section.incidence_deg,
                        section.span_panels, section.span_spacing)
                lines.extend(("SECTION", _numbers(seal), "AFIL", file, "CLAF", _numbers((section.lift_curve_factor,)),
                              "CDCL", "0 0 0 0 0 0"))
                if section.hinge_fraction is not None:
                    tail = _numbers((section.hinge_fraction, *surface.hinge_axis, 1))
                    lines.extend(("CONTROL", f"pitch 1 {tail}", "CONTROL", f"roll {surface.roll_gain} {tail}"))
                profile = _resample(section.profile)
                result[file] = ("wing\n" + "\n".join(_numbers(point) for point in profile) + "\n").encode("ascii")
        result["airplane.avl"] = ("\n".join(lines) + "\n").encode("ascii")
        return result


def _numbers(values):
    return " ".join(f"{value:.12g}" for value in values)


def _wing_geometry(rows):
    edges = [_geometry(section["le_mm"]) for _, section in rows]
    chords = [section["chord_mm"] / 1000 for _, section in rows]
    spans = _local_spans(edges)
    incidences, quarter = [], []
    for i, (edge, chord, (_, source)) in enumerate(zip(edges, chords, rows, strict=True)):
        span = _frame(spans, i)
        up = _cross((1, 0, 0), span)
        chord_direction = _times(_geometry(source["chord_axis"]), 1000)
        incidence = atan2(-_dot(chord_direction, up), chord_direction[0])
        rotated_chord = _sum((cos(incidence), 0, 0), _times(up, -sin(incidence)))
        incidences.append(degrees(incidence))
        quarter.append(_sum(edge, _times(rotated_chord, chord / 4)))
    return edges, chords, incidences, quarter


def _references(main, all_rows, manifest):
    _, chords, _, quarter = _wing_geometry(main)
    widths = [hypot(b[1] - a[1], b[2] - a[2]) for a, b in zip(quarter, quarter[1:])]
    chord_pairs = list(zip(chords, chords[1:]))
    half_area = fsum(width * (a + b) / 2 for width, (a, b) in zip(widths, chord_pairs, strict=True))
    chord_squared = fsum(width * (a*a + a*b + b*b) / 3 for width, (a, b) in zip(widths, chord_pairs, strict=True))
    extents = (abs(section["le_mm"][0] + section["chord_mm"] * (
        x * section["chord_axis"][0] + z * section["up_axis"][0]))
        for _, section in all_rows for x, z in section["profile"])
    cap = manifest["tip_fin"]["cap"]["projected_semispan_mm"]
    return 2 * half_area, chord_squared / half_area, max(max(extents), cap) / 500


def build_deck(export, workbook, catalog, *, reference_xyz_m, fins, reference_cg=None):
    """Compute a stock-style lattice from authenticated source geometry only.

    Fixed reference coordinates are explicit, and callers can supply an independently
    derived installed CG to reject a wrongly selected reference before deck assembly.
    """
    model = reconstruct_model(export, workbook, catalog)
    manifest = json.loads(export["candidate.json"])
    raw = json.loads(export["sections.json"])
    controls = json.loads(export["controls.json"])
    definition = json.loads(export["definition.json"])
    main = raw[manifest["wing_key"]]
    fin = raw[manifest["tip_fin"]["sections_key"]]
    for name in ("le_mm", "chord_axis", "up_axis"):
        vector(main[-1][1][name], fin[0][1][name], f"main-wing/fin join {name}", 2e-5)
    close(main[-1][1]["chord_mm"], fin[0][1]["chord_mm"], "main-wing/fin join chord", 2e-5)
    require(main[-1][1]["profile"] == fin[0][1]["profile"], "main-wing/fin join profile mismatch")
    full = main + fin[1:]
    rows = full if fins else main
    if reference_cg is not None:
        vector(reference_xyz_m, reference_cg, "requested deck reference differs from independently reconstructed CG")
    roots = tuple(reference_xyz_m)
    require(len(roots) == 3 and all(type(value) in (float, int) and isfinite(value) for value in roots), "deck reference is not finite XYZ")
    dimensions = _references(main, full, manifest)
    edges, chords, incidence, _ = _wing_geometry(rows)
    widths = [hypot(b[1] - a[1], b[2] - a[2]) for a, b in zip(edges, edges[1:])]
    strip_counts = [max(1, round(NOMINAL_HALF_STRIPS * width / fsum(widths))) for width in widths]
    hinges = _hinge_fractions(manifest, controls, definition, main)
    offset = manifest["datum_offset_xyz_m"]
    axis = _unit(_geometry(_sub(manifest["elevons"]["elevon_right"]["hinge_end_mm"],
                               manifest["elevons"]["elevon_right"]["hinge_start_mm"])))
    surfaces = []
    for left in (False, True):
        indices = range(len(rows) - 1, -1, -1) if left else range(len(rows))
        panels = [*(reversed(strip_counts) if left else strip_counts), CHORDWISE_PANELS]
        sections = []
        for i, count in zip(indices, panels, strict=True):
            root = edges[i]
            if left:
                root = (root[0], -root[1], root[2])
            profile = tuple(tuple(p) for p in rows[i][1]["profile"])
            terminal = i == (0 if left else len(rows) - 1)
            hinge = hinges.get(rows[i][0]) if i < len(main) else None
            sections.append(Section(_sum(root, offset), chords[i], incidence[i], count, int(terminal), hinge,
                                    profile, 1 + .77 * _thickness(profile)))
        direction = (-axis[0], axis[1], -axis[2]) if left else axis
        surfaces.append(Surface(f"wing {'left' if left else 'right'}", tuple(sections), direction, -1 if left else 1))
    return Deck(model.revision, dimensions, roots, tuple(surfaces), CHORDWISE_PANELS, manifest["sections_sha256"])


def check_geometry(deck, files, *, profile_limit=2e-5, profile_match="archived"):
    """Inspect archived deck cards and the linked profiles against the rebuilt lattice."""
    tokens = [line.split("#", 1)[0].split("!", 1)[0].strip()
              for line in files["airplane.avl"].decode("ascii").splitlines()]
    tokens = [line for line in tokens if line]
    require(tokens[0] == deck.revision and float(tokens[1]) == float(tokens[5]) == 0
            and tuple(map(float, tokens[2].split())) == (0, 0, 0),
            "AVL reference header, symmetry or baseline drag")
    vector(tuple(map(float, tokens[3].split())), deck.dimensions, "native reference area/MAC/span")
    vector(tuple(map(float, tokens[4].split())), deck.reference_xyz_m, "native moment reference")
    starts = [i for i, card in enumerate(tokens) if card == "SURFACE"]
    require(starts and starts[0] == 6, "unexpected native header cards")
    referenced = set()
    maximum_profile_error = 0.0
    for start, end, surface in zip(starts, [*starts[1:], len(tokens)], deck.surfaces, strict=True):
        require(tokens[start + 1] == surface.name and tuple(map(int, tokens[start + 2].split())) == (deck.chordwise, 1),
                "native surface or chordwise lattice differs")
        vector(tuple(map(float, tokens[start + 4].split())), (1,), "native component ID")
        require(tokens[start + 3:start + 7:2] == ["COMPONENT", "CDCL"]
                and not any(map(float, tokens[start + 6].split())), "unexpected native surface induction or drag cards")
        indices = [i for i in range(start, end) if tokens[i] == "SECTION"]
        require(indices and indices[0] == start + 7, "unexpected native surface cards")
        for index, stop, expected in zip(indices, [*indices[1:], end], surface.sections, strict=True):
            row = tuple(map(float, tokens[index + 1].split()))
            vector(row[:3], expected.leading_edge_m, "native section leading edge", 5e-8)
            close(row[3], expected.chord_m, "native section chord", 5e-8)
            close(row[4], expected.incidence_deg, "native section incidence", 5e-7)
            require(row[5:] == (expected.span_panels, expected.span_spacing), "native span panel count or spacing differs")
            cards = {}
            for key, value in zip(tokens[index + 2:stop:2], tokens[index + 3:stop:2], strict=True):
                cards.setdefault(key, []).append(value)
            require(set(cards) == ({"AFIL", "CLAF", "CDCL", "CONTROL"} if expected.hinge_fraction is not None
                                   else {"AFIL", "CLAF", "CDCL"}), "unexpected native section cards")
            file, = cards["AFIL"]
            require(re.fullmatch(r"airplane\.avl\.af\d+", file) is not None and file not in referenced,
                    "missing, unsafe or reused native sidecar name")
            referenced.add(file)
            raw = files[file].decode("ascii").splitlines()
            require(raw[0].strip() == "wing", "native profile name")
            actual = tuple(tuple(map(float, line.split())) for line in raw[1:] if line.strip())
            independent = _resample(expected.profile)
            deviation = max(dist(point, target) for point, target in zip(actual, independent, strict=True))
            close(deviation, 0, f"{surface.name} {profile_match} section profile at {index}", profile_limit)
            maximum_profile_error = max(maximum_profile_error, deviation)
            curve, = cards["CLAF"]
            close(float(curve), expected.lift_curve_factor, "section lift-curve factor", 5e-8)
            polar, = cards["CDCL"]
            require(not any(map(float, polar.split())), "unexpected native section drag polar")
            if expected.hinge_fraction is None:
                continue
            for label, line, gain in zip(("pitch", "roll"), cards["CONTROL"], (1, surface.roll_gain), strict=True):
                identity, *values = line.split()
                require(identity == label, "native signed control name")
                vector(tuple(map(float, values)), (gain, expected.hinge_fraction, *surface.hinge_axis, 1),
                       f"{surface.name} {label} control")
    require(referenced == {name for name in files if re.fullmatch(r"airplane\.avl\.af\d+", name)},
            "incomplete native sidecar inventory")
    return {"strips": deck.strips, "sections": len(referenced), "maximum_profile_point_error_chords": maximum_profile_error}


@dataclass(frozen=True)
class Commands:
    speed_m_s: float
    density_kg_m3: float
    roll_deg: float
    helix: float = 0
    alpha_deg: float | None = None
    lift_coefficient: float | None = None
    pitch_deg: float | None = None
    pitch_coefficient: float | None = None

    def values(self):
        require((self.alpha_deg is None) != (self.lift_coefficient is None), "ambiguous alpha/lift command")
        require((self.pitch_deg is None) != (self.pitch_coefficient is None), "ambiguous pitch/moment command")
        result = {"v": self.speed_m_s, "d": self.density_kg_m3, "b b": 0, "r r": self.helix,
                  "p p": 0, "y y": 0, "d2 d2": self.roll_deg}
        require(self.speed_m_s > 0 and self.density_kg_m3 > 0, "nonpositive native moving condition")
        return result | ({"a a": self.alpha_deg} if self.alpha_deg is not None else {"a c": self.lift_coefficient}) | (
            {"d1 d1": self.pitch_deg} if self.pitch_deg is not None else {"d1 pm": self.pitch_coefficient})


    def script(self, *, alpha_seed_deg=5, pitch_seed_deg=5):
        """Assemble a one-point AVL OPER script without launching a solver."""
        commands = self.values()
        require(all(type(value) in (int, float) and isfinite(value) for value in
                    (*commands.values(), alpha_seed_deg, pitch_seed_deg)), "nonfinite native command")
        prefix = ("plop", "g", "", "oper", "o", "r", "", "m", "mn 0",
                  f"v {commands.pop('v')}", f"d {commands.pop('d')}", "g 9.81", "")
        if "a c" in commands:
            commands = {"a a": alpha_seed_deg, **commands}
        if "d1 pm" in commands:
            commands = {"d1 d1": pitch_seed_deg, **commands}
        suffix = ("x", "ft totals.txt", "fsb body.txt", "st stability.txt", "mrf", "fs strips.txt", "cpom", "", "quit")
        body = [f"{label} {value:.12g}" for label, value in commands.items()]
        return ("\n".join((*prefix, *body, *suffix)) + "\n").encode("ascii")


def check_commands(raw, requested):
    """Match signed commands and trim targets while allowing retained initialization guesses."""
    expected = requested.values()
    observed, positions = {}, {}
    commands = [line.strip() for line in raw.decode("ascii").splitlines()]
    for required in ("oper", "m", "x"):
        require(commands.count(required) == 1, f"native command deck lacks a unique {required} phase")
    operating, parameter_menu, solve = (commands.index(phase) for phase in ("oper", "m", "x"))
    require(operating < parameter_menu < solve, "native command phases are out of order")
    require("quit" not in commands[:solve] and commands.count("quit") <= 1, "native command deck quits before execution")
    physical = ("v", "d", "b b", "r r", "p p", "y y", "d2 d2", "a a", "a c", "d1 d1", "d1 pm")
    administrative = {"", "plop", "g", "oper", "o", "r", "m", "mn 0", "g 9.81", "i", "x", "mrf", "cpom",
                      "s", "done.run", "quit", "ft totals.txt", "fsb body.txt", "st stability.txt", "fs strips.txt"}
    for index, line in enumerate(commands):
        require(line in administrative or any(line.startswith(command + " ") for command in physical),
                "unrecognized native command or physical override")
        for command in physical:
            if line.startswith(command + " "):
                require(command not in observed, f"duplicate native command {command}")
                require(parameter_menu < index < solve, f"native command {command} is outside the pre-solve phase")
                observed[command] = float(line.removeprefix(command + " "))
                require(isfinite(observed[command]), f"native command {command} is nonfinite")
                positions[command] = index
    extras = set(observed) - expected.keys()
    for trim, guess in (("a c", "a a"), ("d1 pm", "d1 d1")):
        if trim in expected and guess in extras:
            require(positions.get(trim, -1) > positions[guess], f"native initializer {guess} overwrites trim command")
            extras.remove(guess)
    require(not extras and expected.keys() <= observed.keys(), "native command basis or coverage differs")
    for field, value in expected.items():
        close(observed[field], value, f"native signed command {field}", 1e-8)
    for prefix in ("ft ", "fsb ", "st ", "fs ", "cpom"):
        require(all(i > solve for i, line in enumerate(commands) if line.startswith(prefix)),
                "native output requested before executing the condition")
