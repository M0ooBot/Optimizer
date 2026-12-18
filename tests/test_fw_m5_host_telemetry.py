import json
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic, sleep

import pytest

from tools.fw_m5_host_telemetry import active_fractions, campaign_rollup, native_family, rollup, timestamp


def test_telemetry_cpu_overlap_rollup():
    start = timestamp("2026-01-01T00:00:05Z")
    end = timestamp("2026-01-01T00:00:20Z")
    first = dict(event="sample", utc="2026-01-01T00:00:10Z", available_ram_bytes=256,
                 cpu_interval_start_utc="2026-01-01T00:00:00Z", cpu_active_fraction={"0": .2},
                 competing_native={"openfoam": {"host": 2, "campaign_cpu_affinity": 1}})
    second = first | dict(utc="2026-01-01T00:00:20Z", available_ram_bytes=128,
                          cpu_interval_start_utc=first["utc"], cpu_active_fraction={"0": .8},
                          errors={"pressure": "OSError"})
    third = first | dict(utc="2026-01-01T00:00:30Z", cpu_interval_start_utc=second["utc"],
                         available_ram_bytes=16, competing_native={"openfoam": {"host": 99}})
    expected = dict(samples=2, samples_with_errors=1, cpu_coverage_s={"0": 15},
                    mean_cpu_active_fraction={"0": .6}, minimum_sampled_available_ram_bytes=128,
                    max_sampled_competing_native={"openfoam": {"host": 2, "campaign_cpu_affinity": 1}})
    assert rollup([first, second, third], start, end) == expected
    shifted = [row | dict(monotonic_s=100 + 10*index, cpu_interval_start_monotonic_s=90 + 10*index,
                          utc="2026-01-02T00:00:00Z")
               for index, row in enumerate((first, second, third))]
    assert rollup(shifted, 95, 110, campaign_clock=True) == expected
    samples = {"complete-window": dict(submitted_monotonic=95, receipt_s=15),
               "missing-window": dict(submitted_monotonic=1, receipt_s=2)}
    combined = campaign_rollup(shifted, samples)
    assert combined["complete-window"] == expected
    assert combined["missing-window"]["samples"] == 0
    assert combined["missing-window"]["cpu_coverage_s"] == {}
    assert active_fractions({0: (100, 50), 1: (999, 0)}, {0: (110, 53), 1: (900, 300)}, {0, 1}) == {"0": .7}
    assert native_family("simpleFoam") == "openfoam"
    assert native_family("avl-velsum") == "avl"
    assert native_family("fw2_flow5_worker"[:15]) == "flow5"
    assert native_family("personal-program") is None


@pytest.mark.skipif(not hasattr(os, "pidfd_open"), reason="Linux pidfd process supervision")
def test_monitor_stops_on_abrupt_campaign_exit_and_keeps_private_data_out(tmp_path):
    fake_native = """
from pathlib import Path
from time import sleep
Path('/proc/self/comm').write_text('simpleFoam')
Path(__import__('sys').argv[1]).touch()
sleep(30)
"""
    marker, ready, log = (tmp_path / name for name in ("native-ready", "observer-ready", "host.jsonl"))
    cpus = str(min(os.sched_getaffinity(0)))
    with subprocess.Popen([sys.executable, "-c", fake_native, str(marker)]) as native, (
        subprocess.Popen([sys.executable, "-c", "from time import sleep; sleep(30)"])
    ) as campaign:
        try:
            until = monotonic() + 5
            while not marker.exists():
                assert monotonic() < until
                sleep(.01)
            cli = Path(__file__).resolve().parents[1] / "tools" / "fw_m5_host_telemetry.py"
            args = ["monitor", "--pid", str(campaign.pid), "--output", str(log), "--cpus", cpus,
                    "--interval", "10", "--ready-file", str(ready)]
            with subprocess.Popen([sys.executable, str(cli), *args]) as observer:
                try:
                    while not ready.exists():
                        assert observer.poll() is None and monotonic() < until
                        sleep(.01)
                    campaign.kill()
                    assert observer.wait(timeout=3) == 0
                finally:
                    if observer.poll() is None:
                        observer.kill()
        finally:
            if campaign.poll() is None:
                campaign.kill()
            native.kill()
    text = log.read_text()
    start, sample, stop = map(json.loads, text.splitlines())
    assert [row["event"] for row in (start, sample, stop)] == ["start", "sample", "stop"]
    assert start["monotonic_s"] <= sample["monotonic_s"] <= stop["monotonic_s"]
    assert sample["available_ram_bytes"] > 0
    assert sample["competing_native"]["openfoam"]["campaign_cpu_affinity"] >= 1
    assert str(tmp_path) not in text and "simpleFoam" not in text
    assert stop["reason"] == "campaign_exited"
