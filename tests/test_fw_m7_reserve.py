from io import StringIO
import json

import pytest

from tools.fw_m7_reserve import hold


def test_reservation_is_exclusive_and_requires_explicit_release(tmp_path):
    class Operator:
        def __iter__(self):
            marker = json.loads((tmp_path / "fw-solver-native.lock/owner.json").read_bytes())
            assert set(marker) == {"owner", "host", "pid", "start_utc"}
            assert marker["owner"] == "M7 verification"
            with pytest.raises(FileExistsError):
                hold(tmp_path, "M9 verification", StringIO("release\n"), StringIO())
            yield "wait\n"
            assert (tmp_path / "fw-solver-native.lock/owner.json").is_file()
            yield "release\n"

    assert hold(tmp_path, "M7 verification", Operator(), StringIO()) == 0
    assert not (tmp_path / "fw-solver-native.lock").exists()


def test_interrupted_or_foreign_reservation_stays_visible(tmp_path):
    class Interrupted:
        def __iter__(self):
            raise KeyboardInterrupt

    assert hold(tmp_path, "native", Interrupted(), StringIO()) == 1
    assert (tmp_path / "fw-solver-native.lock/owner.json").is_file()
    other = tmp_path / "other-common"
    other.mkdir()

    class Tampered:
        def __iter__(self):
            (other / "fw-solver-native.lock/owner.json").write_text("new owner", encoding="utf8")
            yield "release\n"

    with pytest.raises(ValueError, match="identity changed"):
        hold(other, "native", Tampered(), StringIO())
    assert (other / "fw-solver-native.lock/owner.json").read_text(encoding="utf8") == "new owner"
