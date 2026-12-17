"""Solver-free tests for native role selection, evidence linkage and comparison."""

from copy import deepcopy
from io import BytesIO
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import capture
import run


COMMANDS = (b"plop\ng\n\noper\no\nr\n\nm\n\nx\nft totals.txt\nfsb body.txt\nst stability.txt\nmrf\nfs strips.txt\n"
            b"cpom\ns\ndone.run\n\n")


class NativeTests(unittest.TestCase):
    def test_sample_ignores_outcomes_and_keeps_original_attempts(self):
        rows = [dict(case=name, ordinal=str(ordinal), returned=returned) for name, ordinal, returned in [
            ("warm.launch.initial.roll.plus.low", 6, True), ("design.launch.initial.roll.plus.low", 7, False),
            ("design.launch.initial.roll.minus.low", 8, True), ("design.launch.initial.level", 4, True),
            ("design.launch.initial.level", 5, True), ("design.cruise.aft.off", 1, True),
        ]]
        role, selected = capture.select_screen(rows)
        self.assertEqual(role["roll-plus"], "design.launch.initial.roll.plus.low")
        self.assertEqual([row["ordinal"] for row in selected], ["7", "8", "4", "5", "1"])

    def test_complete_foil_reference_and_exact_command_protocol(self):
        lattice = b"test\nAFIL 0 1\nairplane.avl.af0\n"
        input_names = {"airplane.avl", "commands.txt", "airplane.avl.af0"}
        capture.check_inputs(lattice, COMMANDS, input_names)
        capture.check_inputs(lattice.replace(b"AFIL ", b"AFILE "), COMMANDS, input_names)
        with self.assertRaisesRegex(ValueError, "companion"):
            capture.check_inputs(lattice, COMMANDS, input_names - {"airplane.avl.af0"})
        with self.assertRaisesRegex(ValueError, "companion"):
            capture.check_inputs(lattice, COMMANDS, input_names | {"airplane.avl.af1"})
        with self.assertRaisesRegex(ValueError, "Unknown AVL airfoil reference"):
            capture.check_inputs(lattice.replace(b"airplane.avl.af0", b"../airplane.avl.af0"), COMMANDS, input_names)
        with self.assertRaisesRegex(ValueError, "handshake"):
            capture.check_inputs(lattice, COMMANDS + b"quit\n", input_names)

    def test_native_start_and_reap_bind_exact_ordinal_and_deck(self):
        case, ordinal = "design.cruise.aft.off", 9
        archive = {"airplane.avl": "f" * 64, "commands.txt": "e" * 64}
        common = dict(attempt_id="avl:test", case_id=case, operating_point=ordinal, pid=6, start_ticks=10, method="avl")
        events = [dict(common, event="native_started", at=10., command_sha256=archive["commands.txt"],
                       lattice_sha256=archive["airplane.avl"]),
                  dict(common, event="native_finished", at=12., point_returned=True, returncode=0, status="returned")]
        scheduler = dict(events=dict(native_and_observations=events))
        index = dict(evidence_index={case: dict(attempts={str(ordinal): dict(native=archive)})},
                     work=dict(method_counts=dict(avl=dict(native_attempts_started=1, native_attempts_reaped=1))))
        bound = capture.match_ledger(index, scheduler, 1)
        self.assertEqual(bound[0]["files"], archive)
        corrupted = deepcopy(scheduler)
        corrupted["events"]["native_and_observations"][0]["command_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "deck differs"):
            capture.match_ledger(index, corrupted, 1)

    def test_corrupt_or_symlink_artifact_is_rejected(self):
        with TemporaryDirectory() as path:
            root = Path(path).resolve()
            (root / "file").write_bytes(b"deck")
            expected = capture.raw_hash(b"deck")
            self.assertEqual(capture.bound_bytes(root, "file", expected), b"deck")
            (root / "other").symlink_to(root / "file")
            with self.assertRaisesRegex(ValueError, "symlink"):
                capture.bound_bytes(root, "other", expected)
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                capture.bound_bytes(root, "file", capture.raw_hash(b"different"))

    def test_paired_diagnostic_and_rss_mutations_fail(self):
        proof = dict(files={"totals.txt": "example"}, full_log_sha256="log", done_sha256="done", exit=0,
                     operating_points=1, peak_rss_kib=100)
        run.compare_pair(proof, proof)
        with self.assertRaisesRegex(ValueError, "diagnostic"):
            run.compare_pair(proof, proof | {"full_log_sha256": "changed"})
        with self.assertRaisesRegex(ValueError, "RSS"):
            run.compare_pair(proof, proof | {"peak_rss_kib": 106})

    def test_loader_requires_complete_resolved_paths(self):
        with patch.object(run.subprocess, "check_output", return_value="\tlibexample.so => not found\n"):
            with self.assertRaisesRegex(ValueError, "unresolved"):
                run.runtime_libraries(Path("unused"))

    def test_fake_dispatch_uses_exact_argv_and_keeps_quit_after_barrier(self):
        with TemporaryDirectory() as path:
            root = Path(path).resolve()
            reference, output = root / "reference", root / "output"
            reference.mkdir()
            executable = root / "fake-avl"
            executable.write_bytes(b"synthetic executable identity")
            stdout = b"Athena Vortex Lattice Program Version 3.52\nFactoring normalwash AIC matrix\n"
            payload = {name: b"test output" for name in capture.NUMERICAL}
            payload.update({"airplane.avl": b"test lattice\n", "commands.txt": COMMANDS, "stdout.txt": stdout})
            for name, data in payload.items():
                (reference / name).write_bytes(data)
            stdin = BytesIO()
            proc = SimpleNamespace(pid=40, returncode=None, stdin=stdin, poll=lambda: None)

            def mark_point(pid):
                self.assertEqual(pid, 40)
                self.assertEqual(stdin.getvalue(), COMMANDS)
                for name in capture.NUMERICAL:
                    (output / name).write_bytes(payload[name])
                (output / "merged-stdout.txt").write_bytes(stdout)
                (output / "done.run").write_bytes(b"point complete")
                return {"pid": 41, "group": 40, "start_ticks": 1235}

            def quit_only(data, timeout):
                self.assertEqual((data, timeout), (b"quit\n", 2))
                self.assertEqual((output / "stdout.txt").read_bytes(), stdout)
                (output / "merged-stdout.txt").write_bytes(stdout + b"quit completed\n")
                (output / "peak-rss-kib.txt").write_text("42", encoding="ascii")
                proc.returncode = 0

            proc.communicate = quit_only
            with patch.object(run.subprocess, "Popen", return_value=proc) as popen, \
                    patch.object(run, "process_stat", return_value={"start_ticks": 1234}), \
                    patch.object(run, "child_identity", side_effect=mark_point), \
                    patch.object(run, "group_exists", return_value=False), patch.object(run, "stop_group"):
                record = run.invoke(output, reference, dict(files={name: capture.raw_hash(raw) for name, raw in payload.items()},
                                                            retry=False, exit=0), executable,
                                    capture.raw_hash(executable.read_bytes()), lambda: None)
            argv, = popen.call_args.args
            self.assertEqual(argv, ["/usr/bin/time", "-f", "%M", "-o", "peak-rss-kib.txt", str(executable), "airplane.avl"])
            self.assertEqual(popen.call_args.kwargs["stderr"], subprocess.STDOUT)
            self.assertTrue(popen.call_args.kwargs["start_new_session"])
            self.assertEqual(record["peak_rss_kib"], 42)


if __name__ == "__main__":
    unittest.main()
