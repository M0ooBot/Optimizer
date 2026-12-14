"""Check frozen replay assembly and decisions used to accept timing evidence."""

from pathlib import Path

import pytest

from tools.fw_study_2 import verify
from tools.fw_study_2.runtime.audit import compare, duration_overlap
from tools.fw_study_2.runtime.build_avl import instrument
from tools.fw_study_2.runtime.replay import collect_matrix_log, command_block, load_stability, modify_incidence


def test_matrix_refresh_inserted_after_both_upstream_rebuild_paths():
    original = """       LAIC = .TRUE.
       LVEL = .TRUE.
      SUBROUTINE VELSUM
C
      DO I = 1, NVOR
C--- velocity contribution from body sources and doublets
"""
    instrumented = instrument(original)
    assert instrumented.count("CALL STUDY2_MATRIX_CHANGED") == 2
    assert "CALL STUDY2_MATRIX_CHANGED\n       LAIC" in instrumented
    assert "CALL STUDY2_MATRIX_CHANGED\n       LVEL" in instrumented
    assert "CALL STUDY2_VELSUM" in instrumented
    assert "velocity contribution from body sources and doublets" in instrumented
    with pytest.raises(ValueError, match="Expected one"):
        instrument(original.replace("       LAIC = .TRUE.", ""))


def test_same_size_change_keeps_both_sides_and_preserves_other_sections():
    original = """model
SECTION
# layout
0 0.25 0 0.5 1.0 1 0
SECTION
# layout
0 -0.25 0 0.5 -2.0 1 0
SECTION
# layout
0 0.47 0 0.1 3.0 1 0
"""
    new, count = modify_incidence(original)
    assert count == 2
    assert "0 0.25 0 0.5 1.75000000 1 0" in new
    assert "0 -0.25 0 0.5 -1.25000000 1 0" in new
    assert "0 0.47 0 0.1 3.0 1 0" in new
    assert len(new.splitlines()) == len(original.splitlines())


def test_mrf_and_failed_state_are_explicit(tmp_path):
    commands = command_block("return", "A", (4, None, 4), load=True)
    assert commands[0] == "load A.avl"
    assert commands.count("x") == 3
    assert "a c 50" in commands
    assert commands.count("a a 4") == 2
    path = tmp_path / "case.stb"
    assert load_stability(path) is None
    path.write_text("Stability-axis derivatives...\n 1.2 .1 | z' force CL : CLa, CLb\n")
    assert load_stability(path) == {"z' force CL : CLa, CLb": [1.2, .1]}
    path.write_text("Stability-axis derivatives...\n NaN .1 | z' force CL : CLa, CLb\n")
    with pytest.raises(ValueError, match="Nonfinite"):
        load_stability(path)


def test_gpu_activity_parser_and_window_overlap():
    log = """STUDY2_CUDA_INIT 1 2 120804
STUDY2_MATRIX_WRITE 2 1
STUDY2_MATRIX_WRITE 2 2
STUDY2_MATRIX 2 32 2 3 4 49152
STUDY2_PRODUCTS 1 2 7 4 5 6 7 1792 10752
"""
    decoded = collect_matrix_log(log)
    assert decoded["device_init"][0]["cublas_version"] == 120804
    assert decoded["products"][0]["gpu"]
    assert decoded["matrix_preparations"][0]["uploaded_bytes"] == 49152
    assert duration_overlap(5, 6, [(2, 4), (5.2, 5.4), (5.9, 7)]) == pytest.approx(.3)
    with pytest.raises(ValueError, match="STUDY2_ERROR"):
        collect_matrix_log("STUDY2_ERROR cuInit 1")


def test_numerical_parity_still_requires_rosters_and_validity():
    changes = []
    compare(dict(values=[1e-15, .2], valid=True), dict(values=[-1e-15, .2000000001], valid=True),
            "first", changes)
    assert not changes
    compare(dict(valid=True, values=[.2]), dict(valid=1, values=[.2, .3]), "second", changes)
    assert {item["path"] for item in changes} == {"second.valid", "second.values"}


def test_inventory_rejects_duplicate_and_traversal(tmp_path):
    inventory = Path(tmp_path) / "evidence.sha256"
    inventory.write_text(f"{'0' * 64}  foo.md\n{'f' * 64}  foo.md\n")
    with pytest.raises(ValueError, match="Duplicate"):
        verify.entries(inventory)
    inventory.write_text(f"{'0' * 64}  ../foo.md\n")
    with pytest.raises(ValueError, match="Unsafe"):
        verify.entries(inventory)
