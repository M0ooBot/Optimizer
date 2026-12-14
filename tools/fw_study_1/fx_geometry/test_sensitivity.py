import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from .sensitivity import VARIANTS, geometry_for, ll_states


class NativeStatusRegression(TestCase):
    def test_successful_archived_ll_summary_has_no_status_field(self):
        geometry, _ = geometry_for("baseline")
        native_result = SimpleNamespace(summary={"CL":.4,"CD":.03,"Cm":-.07,"closure_N":0.}, strips={})
        with patch("tools.fw_study_1.fx_geometry.sensitivity.run_ll", return_value=native_result):
            with TemporaryDirectory() as tempdir:
                artifact=Path(tempdir)/"ll.jsonl.gz"
                points, limitation=ll_states(geometry,"baseline",artifact)
                with gzip.open(artifact,"rt",encoding="utf-8") as stream:
                    raw=[json.loads(line) for line in stream]
        self.assertIsNone(limitation)
        self.assertEqual(len(points),26)
        self.assertEqual(len(raw),len(points))
        self.assertTrue(all(row["status"]=="ok" for row in points))
        self.assertTrue(all(row["case"]["status"]=="ok" for row in raw))

    def test_signed_combined_displacements_respect_pointwise_budget(self):
        for name, (family, _, _) in VARIANTS.items():
            if family=="process":
                with self.subTest(variant=name):
                    _, provenance=geometry_for(name)
                    self.assertLessEqual(provenance["displaced_ordinate_max_mm"],.127)
