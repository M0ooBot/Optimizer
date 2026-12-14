"""Refuse unverifiable frozen inputs before starting a cruise or pitch solver."""

import hashlib
import json

import pytest

from tools.aero29.cruise import pitch


def test_cruise_load_verifies_every_bound_input_before_preparing_solver(tmp_path, monkeypatch):
    frozen = tmp_path / "frozen"
    expected = dict()
    for name, content in (
        ("inputs/designs/flying-wing-1/geometry/b19/sections.json", b"sections"),
        ("inputs/designs/flying-wing-1/workbook.xlsx", b"workbook"),
        ("inputs/catalog/prop.json", b"catalog"),
        ("result.json", b"archived state"),
    ):
        path = frozen / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        expected[name] = hashlib.sha256(content).hexdigest()
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"input_sha256": expected}))

    class ReachedSolverPreparation(Exception):
        pass

    def preparation(*_):
        raise ReachedSolverPreparation

    monkeypatch.setattr(pitch, "MANIFEST", manifest)
    monkeypatch.setattr(pitch, "prepare_flying_wing_screen", preparation)

    for name in expected:
        path = frozen / name
        original = path.read_bytes()
        path.write_bytes(b"changed input")
        with pytest.raises(ValueError, match="Mismatch in frozen B19 file") as caught:
            pitch.load_study(frozen)
        assert name in str(caught.value)
        path.write_bytes(original)
    with pytest.raises(ReachedSolverPreparation):
        pitch.load_study(frozen)
