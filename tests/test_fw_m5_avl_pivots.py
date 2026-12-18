"""Bind the isolated pivot patch and executable OPER commands to the stated comparison."""

import pytest

from tools.fw_m5_avl_pivots import patch_pivots, state_commands


def test_patch_changes_only_thickness_pivot_storage():
    head = "      CALL BAKSUB(NMAX,N,AIC,IAPIV,RHS)\n"
    routine = ("      SUBROUTINE CPTHK\n"
               "      DIMENSION RHS(NCMAX), WORK(NCMAX)\n"
               "        CALL LUDCMP(NCMAX,NVC,AICT,IAPIV,WORK)\n"
               "        CALL BAKSUB(NCMAX,NVC,AICT,IAPIV,RHS)\n"
               "      END ! CPTHK")
    tail = "\n      CALL LUDCMP(NMAX,N,AIC,IAPIV,WORK)\n"
    result = patch_pivots(head + routine + tail)
    assert result.startswith(head) and result.endswith(tail)
    assert result.count("IAPIV") == 2
    assert result.count("ITHKPIV") == 3
    assert "INTEGER ITHKPIV(NCMAX)" in result
    with pytest.raises(ValueError, match="Unrecognized"):
        patch_pivots(result)


def test_oper_rates_follow_declared_mode_and_reference(tmp_path):
    shifted = tmp_path / "shifted"
    shifted.mkdir()
    (shifted / "airplane.avl").write_text("#Xref    Yref    Zref\n.31 .007 -.0045\n")
    declaration = "oper\nm\nmn 0\nv 12.0\n\na a 5.0\nr r 0.0\np p 0.0\ny y 0.0\nx\n"
    for case in ("fixed-trim", "trim-repeat", "roll-positive", "roll-negative"):
        (tmp_path / f"{case}.txt").write_text(declaration)
    for case in ("fixed-trim", "trim-repeat"):
        assert "r r 0.0\np p 0.0\n" in state_commands(tmp_path, "shifted", case)
    assert "r r 0.07\np p 0.0\n" in state_commands(tmp_path, "shifted", "roll-positive")
    assert "r r -0.07\np p 0.0\n" in state_commands(tmp_path, "shifted", "roll-negative")
    assert "r r 0.0\np p 0.0\n" in state_commands(tmp_path, "base", "roll-positive")
    changed = state_commands(tmp_path, "shifted", "fixed-trim", change_reference=True)
    assert changed.startswith("re\nx\n.31\ny\n.007\nz\n-.0045\n\n")
    assert changed.endswith("cpom\ns\nfinished.run\n")
