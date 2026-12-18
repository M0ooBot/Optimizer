"""Fault controls for the public K7 browser receipts and exports."""

from copy import deepcopy
from hashlib import sha256
import json
import unittest

import installed_browser as browser


class BrowserEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.public = browser.load_public()
        cls.blobs = {f"browser/{revision}/{name}": browser.blob(f"browser/{revision}/{name}")
                     for revision in ("b06", "b06m7")
                     for name in ("off-high-roll-minus-export.json", "off-high-roll-plus-export.json",
                                  "wing-loading-export.json")}

    def setUp(self):
        self.args = deepcopy(self.public)
        self.blobs = self.__class__.blobs.copy()
        self.parent = self.args[0]["browser"]["b06"]

    def verify(self):
        return browser.verify(*self.args, read_blob=self.blobs.__getitem__)

    def substitute_export(self, filename, case_id, evidence_id, data):
        raw = json.dumps(data).encode()
        self.blobs[f"browser/b06/{filename}"] = raw
        checksum = sha256(raw).hexdigest()
        self.parent["public_assets_sha256"][filename] = checksum
        tx = next(tx for tx in self.parent["browser_export_transactions"]
                  if (tx["case_id"], tx["evidence_id"]) == (case_id, evidence_id))
        tx.update(bytes=len(raw), sha256=checksum)

    def test_public_exports(self):
        results = self.verify()
        self.assertGreater(results["b06"]["outer_share_pct"], results["b06m7"]["outer_share_pct"])

    def test_missing_high_off_transaction(self):
        self.parent["browser_export_transactions"].pop(-3)
        with self.assertRaisesRegex(ValueError, "export transaction coverage"):
            self.verify()

    def test_stale_revision_with_matching_byte_digests(self):
        filename = "wing-loading-export.json"
        data = json.loads(self.blobs[f"browser/b06m7/{filename}"])
        self.substitute_export(filename, browser.CRUISE, f"{browser.CRUISE}:native-strips", data)
        with self.assertRaisesRegex(ValueError, "export owner"):
            self.verify()

    def test_rehashed_helix_reversal(self):
        filename = "off-high-roll-minus-export.json"
        data = json.loads(self.blobs[f"browser/b06/{filename}"])
        case_id = data["case"]["case_id"]
        data["case"]["point"]["state"]["helix"] *= -1
        self.substitute_export(filename, case_id, None, data)
        with self.assertRaisesRegex(ValueError, "signed empty interval export"):
            self.verify()

    def test_rehashed_load_redistribution(self):
        filename = "wing-loading-export.json"
        data = json.loads(self.blobs[f"browser/b06/{filename}"])
        row = next(row for row in data["rows"] if 0.30 < row["y_m"] < 0.40)
        row["lift_n"] *= 1.1
        row["lift_per_span_n_m"] *= 1.1
        row["force_wind_n"][2] *= 1.1
        self.parent["plots"]["cruise"]["rows_sha256"] = browser.rows_digest(data["rows"])
        self.substitute_export(filename, browser.CRUISE, f"{browser.CRUISE}:native-strips", data)
        with self.assertRaisesRegex(ValueError, "matched cruise load distribution"):
            self.verify()

    def test_changed_installation(self):
        self.parent["installation"]["motor"]["thrust_point_xyz_m"][0] -= 0.01
        with self.assertRaisesRegex(ValueError, "installation or W9"):
            self.verify()

    def test_child_substitution(self):
        artifacts = self.args[1]["artifacts"]
        artifacts["targeted-child"]["run_id"] = artifacts["original-v2"]["run_id"]
        with self.assertRaisesRegex(ValueError, "targeted-child retained identity"):
            self.verify()

    def test_browser_inventory_change(self):
        self.parent["saved_inventory_after_sha256"] = "f" * 64
        with self.assertRaisesRegex(ValueError, "browser preservation"):
            self.verify()


if __name__ == "__main__":
    unittest.main()