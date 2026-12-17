"""Exercise the publication supplement without a service or native worker."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import publication_capture as capture
import publication_compare as compare


def fixture(scratch):
    case = "case"
    state = {"state_id": "case-local", "loads": {"strips": [1], "force_n": 2}}
    observed = dict(full=capture.mission_hash(state), summary=capture.mission_hash(compare.observation_summary(state)))
    dense = dict(id=case, state=state, observation_hashes=observed)

    def store(data):
        sha = capture.digest(data)
        relative = f"objects/{sha}"
        capture.save(scratch / relative, data)
        return dict(sha256=sha, file=relative, length=len(data))

    case_descriptor = store(capture.runtime_bytes(dense))
    native = {name: store(text) for name, text in (("airplane.avl", b"test deck"), ("commands.txt", b"test commands"))}
    identity_data = dict(run_id="test request")
    mission = dict(identity_data=identity_data, identity=capture.mission_hash(identity_data),
                   records={case: dict(observation_hashes=observed)})
    flow = dict(schema=capture.FLOW_SCHEMA, mission_identity=mission["identity"], selection={}, comparisons={})
    old_facts = {"flow5_files": {}, "cases": []}
    sources = {}
    for phase in sorted(capture.PHASES):
        name = "direct/example.txt"
        raw = phase.encode()
        capture.save(scratch / "flow5" / phase / name, raw)
        flow["selection"][phase] = dict(selected=dict(case_id=case))
        flow["comparisons"][phase] = dict(artifacts={name: capture.digest(raw)})
        old_facts["flow5_files"][phase] = flow["comparisons"][phase]["artifacts"]
        sources[phase] = dict(native_attempts=[dict(worker_attempt_ordinal="1",
                                                    native_sha256={n: item["sha256"] for n, item in native.items()})])
    references = {mission["identity"]: "@MISSION@"} | {sha: f"@OBSERVATION:{case}:{basis}@" for basis, sha in observed.items()}
    strict = compare.old.strict
    old_facts["flow5_sha256"] = capture.digest(strict.canonical(strict.physical(flow, references)))
    old_facts["cases"].append(dict(case_id=case, source_case=case,
                                  dense_case_sha256=capture.digest(strict.canonical(strict.physical(dense, references)))))
    return dict(flow5=flow, mission=mission,
                evidence={case: dict(case=case_descriptor, attempts={"1": dict(native=native)})}), old_facts, sources


class PublicationPairTests(unittest.TestCase):
    def test_sidecar_reproduces_bound_flow5_and_rejects_changed_selected_deck(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            target = root / "sidecar"
            runtime, expected, lineage = fixture(root / "scratch")
            bound = capture.capture(target, compare.old.strict, runtime, root / "scratch", expected)
            control = dict(outcome=dict(facts=expected, forensics=dict(full_flow5=bound | {"overlay_sha256": "test"})),
                           result=dict(flow5=runtime["flow5"]))
            flow, mission, data = compare.read_sidecar(target, control, dict(lineage=lineage), "test")
            references, _, _ = compare.original_references(mission, data, expected)
            strict = compare.old.strict
            self.assertEqual(capture.digest(strict.canonical(strict.physical(flow, references))), expected["flow5_sha256"])
            (target / "selected_avl/climb/1/airplane.avl").write_bytes(b"changed deck")
            with self.assertRaisesRegex(ValueError, "raw byte verification"):
                compare.read_sidecar(target, control, dict(lineage=lineage), "test")

    def test_missing_sidecar_retains_original_supplement(self):
        strict = SimpleNamespace(retain_forensics=lambda *args: dict(issues=[], vsm="legacy vsm"))
        capture.extend(strict, Path("unused"), "test")
        with patch.object(capture, "capture", side_effect=ValueError("missing bytes")):
            supplemental = strict.retain_forensics(None, None, None, None, None)
        self.assertEqual(supplemental["vsm"], "legacy vsm")
        self.assertEqual(supplemental["issues"], [dict(channel="full_flow5_sidecar", error_type="ValueError")])

    def test_worker_json_only_masks_exact_top_level_clock_tokens(self):
        body = dict.fromkeys(sorted(compare.old.source.FLOW_SECONDS), 1.23) | {"real_value": 3}
        first = (json.dumps(body, indent=4) + "\n").encode()
        updated = deepcopy(body)
        updated["wall_seconds"] = 1.4
        second = (json.dumps(updated, indent=4) + "\n").encode()
        self.assertEqual(compare.mask_worker_json(first), compare.mask_worker_json(second))
        self.assertNotEqual(compare.mask_worker_json(first), compare.mask_worker_json(second.replace(b": 3", b": 4")))
        with self.assertRaisesRegex(ValueError, "byte layout"):
            compare.mask_worker_json(second.replace(b'    "wall_seconds"', b'  "wall_seconds"'))

    def test_phase_clock_total_rejects_unbounded_stages(self):
        timings = {role: dict(deck=1, worker=1, read=1) for role in compare.ROLES}
        timings.update(artifact_hashes=1, reconstruction=1)
        row = dict(elapsed_s=9, timings_s=timings)
        normalized = deepcopy(row)
        compare.clocks(normalized)
        self.assertIsNone(normalized["elapsed_s"])
        with self.assertRaisesRegex(ValueError, "measured phase"):
            compare.clocks(row | {"elapsed_s": 7})


if __name__ == "__main__":
    unittest.main()
