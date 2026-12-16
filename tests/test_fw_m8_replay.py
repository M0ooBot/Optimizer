import json

import pytest

from tools.fw_m8.physics import STUDIES
from tools.fw_m8.replay import CORE_COUNTS, SHARED_WINNER_CODES, render, replay


def test_public_replay_preserves_anomaly_and_detects_wrong_governor():
    pytest.importorskip("numpy")
    result = replay()
    assert result["status"] == "controls_passed_with_archive_anomaly"
    assert result["solver_calls"] == 0
    assert all(result["gates"].values())
    assert result["core_roster"]["expected_by_phase"] == CORE_COUNTS
    assert result["core_roster"]["observed_by_phase"] == CORE_COUNTS
    assert len(result["physical"]["legacy_installed_context_conflicts"]) == 12
    fault = result["scoring"]["shared_wrong_winner"]
    assert fault["case_id"] == "cold-low.cruise.pack_forward.off"
    assert fault["rank"] == 12
    assert fault["observed_finding_codes"] == SHARED_WINNER_CODES
    assert not result["scoring"]["positive_control_findings"]

    archived = (STUDIES / "m8/public-replay.json").read_text(encoding="utf-8")
    assert result == json.loads(archived)
    assert render(result) == archived
