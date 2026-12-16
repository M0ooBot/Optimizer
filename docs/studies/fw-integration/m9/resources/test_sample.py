"""Mock procfs/sysfs and observer report tests. No live processes are inspected."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import sample


class MockTreeTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.proc = self.root / "proc"
        self.proc.mkdir()
        self.sys = self.root / "sys"
        self.sys.mkdir()

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="ascii")

    def process(self, pid, parent, started, rss_kib=None, cpus="0-1,4", state="S"):
        fields = [state, str(parent)] + ["0"] * 17 + [str(started), "0", "0"]
        self.write(f"proc/{pid}/stat", f"{pid} (do not retain ) /private/path) " + " ".join(fields))
        status = "Name:\tkeep private\n"
        if rss_kib is not None:
            status += f"VmRSS:\t{rss_kib} kB\n"
        if cpus is not None:
            status += f"Cpus_allowed_list:\t{cpus}\n"
        self.write(f"proc/{pid}/status", status)

    def tree(self, *roots):
        return sample.TreeSampler(roots, proc=self.proc, sys_root=self.sys)

    def at(self, tree, elapsed=100, claims=None):
        return tree.sample(started_ns=elapsed, claims=claims)

    def test_client_server_and_worker_accounted_once_with_nested_root(self):
        self.process(10, 1, 100, 1048576)
        self.process(11, 10, 101, 2097152)
        self.process(12, 11, 110, 1048576, cpus="4")
        self.process(20, 1, 90, 100, cpus="7")
        state = self.at(self.tree(sample.Identity(10, 100), sample.Identity(11, 101)))
        self.assertEqual([p["pid"] for p in state["processes"]], [10, 11, 12])
        self.assertEqual([p["relation"] for p in state["processes"]], ["root", "root", "descendant"])
        self.assertTrue(state["complete_sample"])
        self.assertEqual(state["sampled_tree_rss_mib"], 4096)
        self.assertEqual(state["budget_minus_rss_mib"], 8192)
        self.assertIsNone(state["budget_minus_rss_and_unused_claims_mib"])
        self.assertEqual(state["processes"][0]["affinity_cpu_ranges"], [[0, 1], [4, 4]])
        self.assertNotIn("private", json.dumps(state))

    def test_recycled_root_is_not_rebound_and_previously_seen_children_remain(self):
        root = sample.Identity(10, 100)
        self.process(10, 1, 100, 1024)
        self.process(11, 10, 101, 2048)
        tree = self.tree(root)
        self.assertEqual(self.at(tree)["sampled_tree_rss_mib"], 3)
        self.process(10, 1, 300, 8192)
        self.process(11, 1, 101, 2048)
        self.process(12, 10, 310, 8192)
        state = self.at(tree)
        self.assertEqual(state["roots"][0]["state"], "changed")
        self.assertIsNone(state["sampled_tree_rss_mib"])
        self.assertEqual(state["known_rss_subtotal_mib"], 2)
        self.assertEqual(state["processes"][0]["relation"], "previously_seen_descendant")
        self.assertEqual(state["processes"][0]["pid"], 11)

    def test_unknown_rss_does_not_become_zero_and_zombie_is_explicit(self):
        root = sample.Identity(10, 100)
        self.process(10, 1, 100, 2048)
        self.process(11, 10, 101, cpus=None)
        self.process(12, 10, 102, state="Z")
        state = self.at(self.tree(root))
        self.assertFalse(state["complete_sample"])
        self.assertEqual(state["known_rss_subtotal_mib"], 2)
        self.assertIsNone(state["budget_minus_rss_mib"])
        self.assertIsNone(state["processes"][1]["rss_kib"])
        self.assertIsNone(state["processes"][1]["affinity_cpu_ranges"])
        self.assertEqual(state["processes"][2]["rss_kib"], 0)

    def test_state_change_is_benign_but_identity_race_nulls_detail(self):
        root = sample.Identity(10, 100)
        original = sample.Stat(root, 1, "S")
        self.process(10, 1, 100, 4096)
        tree = self.tree(root)
        with patch.object(sample, "process_stat", side_effect=[original, sample.Stat(root, 1, "R")]):
            self.assertEqual(self.at(tree)["sampled_tree_rss_mib"], 4)
        with patch.object(sample, "process_stat", side_effect=[original, sample.Stat(sample.Identity(10, 101), 1, "S")]):
            state = self.at(tree)
        self.assertIsNone(state["sampled_tree_rss_mib"])
        self.assertIsNone(state["processes"][0]["affinity_cpu_ranges"])
        self.assertFalse(state["processes"][0]["identity_verified"])

    def test_ambiguous_parent_or_unreadable_proc_keeps_total_unknown(self):
        root = sample.Identity(10, 100)
        self.process(10, 1, 100, 2048)
        self.process(11, 10, 90, 8192)
        self.write("proc/17/stat", "malformed or inaccessible")
        state = self.at(self.tree(root))
        self.assertEqual(state["inconsistent_link_count"], 1)
        self.assertEqual(state["unreadable_during_scan"], 1)
        self.assertEqual(state["known_rss_subtotal_mib"], 2)
        self.assertIsNone(state["sampled_tree_rss_mib"])
        self.assertNotIn(11, [p["pid"] for p in state["processes"]])

    def test_host_signals_and_authoritative_claim_residual_are_distinct(self):
        root = sample.Identity(10, 100)
        self.process(10, 1, 100, 4096, cpus="0,4")
        self.write("proc/meminfo", "MemAvailable: 8192 kB\n")
        self.write("proc/pressure/cpu", "some avg10=1.11 avg60=0.80 avg300=0.10 total=145\n")
        self.write("sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq", "3245000\n")
        self.write("sys/class/thermal/thermal_zone0/temp", "42000\n")
        fixture = dict(schema=sample.CLAIMS_SCHEMA, roots=[root.as_dict()], complete=True,
                       monotonic_ns=95, unused_claims_mib=10)
        self.write("claims.json", json.dumps(fixture))
        claims = sample.claims_at(self.root / "claims.json", 100, 9, (root,))
        state = self.at(self.tree(root), claims=claims)
        self.assertEqual(state["host"]["available_mib"], 8)
        self.assertEqual(state["host"]["pressure"]["cpu"]["some"]["total_us"], 145)
        self.assertIsNone(state["host"]["pressure"]["memory"]["full"])
        self.assertEqual(state["host"]["cpu_frequency_khz"]["0"], 3245000)
        self.assertEqual(state["host"]["thermal_milli_celsius"]["thermal_zone0"], 42000)
        self.assertEqual(state["budget_minus_rss_mib"], 12284)
        self.assertEqual(state["budget_minus_rss_and_unused_claims_mib"], 12274)
        self.assertEqual(sample.claims_at(self.root / "claims.json", 110, 9, (root,))["state"], "outside_sample_window")
        other = sample.Identity(15, 100)
        self.assertEqual(sample.claims_at(self.root / "claims.json", 100, 9, (other,))["state"], "different_roots")

    def test_window_summary_preserves_unknown_data_and_coverage_gaps(self):
        root = sample.Identity(10, 100)
        tree = self.tree(root)
        rows = []
        for start, rss in ((100, 2048), (200, 4096), (400, None)):
            self.process(10, 1, 100, rss)
            state = self.at(tree, start)
            state.update(finished_monotonic_ns=start + 5, cadence_slots_missed=int(start == 400))
            rows.append(state)
        summary = sample.summarize(rows, from_ns=99, to_ns=410)
        self.assertEqual(summary["samples"], 3)
        self.assertEqual(summary["complete_samples"], 2)
        self.assertEqual(summary["peak_sampled_tree_rss_mib"], 4)
        self.assertEqual(summary["largest_start_gap_ns"], 200)
        self.assertEqual(summary["missed_scheduled_samples"], 1)
        self.assertEqual(summary["earliest_sample_after_window_start_ns"], 1)
        self.assertEqual(summary["latest_sample_before_window_end_ns"], 5)
        self.assertIsNone(summary["minimum_claim_adjusted_headroom_mib"])

    def test_capture_reader_retains_complete_prefix_and_rejects_overlap(self):
        header = dict(schema=sample.SCHEMA, record="header")
        first = dict(record="sample", started_monotonic_ns=10, finished_monotonic_ns=20)
        second = dict(record="sample", started_monotonic_ns=19, finished_monotonic_ns=25)
        path = self.root / "capture.jsonl"
        rows = "\n".join(json.dumps(row) for row in (header, first))
        self.write("capture.jsonl", rows + '\n{"record":')
        self.assertEqual(sample.read_capture(path), ([first], None, True))
        self.write("capture.jsonl", rows + "\n" + json.dumps(second) + "\n")
        with self.assertRaisesRegex(ValueError, "clock or record order"):
            sample.read_capture(path)


if __name__ == "__main__":
    unittest.main()
