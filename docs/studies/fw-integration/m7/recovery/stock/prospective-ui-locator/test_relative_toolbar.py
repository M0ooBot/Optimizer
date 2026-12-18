"""Source-only regression controls for the prospective one-token export locator patch."""

import ast
from hashlib import sha256
from pathlib import Path
import unittest
from unittest.mock import Mock


ROOT = Path(__file__).resolve().parent
ORIGINAL_SHA = "a98ae85318a10f52b899374064f064e090afb3cacaf1828f941af39a33484113"
PROSPECTIVE_SHA = "d3584a49475b8a0dc01abb4e88479ea1b357e3d5c1686426bc8fa7fc0bab60f6"


def export_selection(source):
    """Run only the two locator and download-call statements with recording stand-ins."""
    browser, = [node for node in ast.parse(source).body
                if isinstance(node, ast.FunctionDef) and node.name == "browser_checks"]
    assignments = {}
    for name in ("toolbar", "exported"):
        statement, = [node for node in ast.walk(browser) if isinstance(node, ast.Assign)
                      and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                      and node.targets[0].id == name]
        assignments[name] = statement
    selection = ast.Module(body=list(assignments.values()), type_ignores=[])
    page, panel, download = Mock(), Mock(), Mock()
    exec(compile(selection, "<balance export selection>", "exec"),
         {"page": page, "panel": panel, "downloaded": download})
    return page, panel, download


class RelativeToolbarControls(unittest.TestCase):
    def setUp(self):
        self.original = (ROOT.parent / "ui_readback.py").read_bytes()
        patch = (ROOT / "ui-readback-relative-toolbar.patch").read_bytes().splitlines(keepends=True)
        old, = [line[1:] for line in patch if line.startswith(b"- ")]
        new, = [line[1:] for line in patch if line.startswith(b"+ ")]
        self.assertEqual(sha256(self.original).hexdigest(), ORIGINAL_SHA)
        self.assertEqual(self.original.count(old), 1)
        self.assertEqual(new, old.replace(b"has=panel.", b"has=page."))
        self.candidate = self.original.replace(old, new)

    def test_patch_yields_the_exact_lf_prospective_source(self):
        self.assertEqual(sha256(self.candidate).hexdigest(), PROSPECTIVE_SHA)
        self.assertNotIn(b"\r", self.candidate)
        self.assertEqual(len(self.candidate), len(self.original) - 1)
        compile(self.candidate, "<prospective driver>", "exec")

    def test_candidate_uses_relative_inner_label_and_same_download_call(self):
        old_page, old_panel, _ = export_selection(self.original)
        old_page.get_by_text.assert_not_called()
        old_panel.locator.return_value.filter.assert_called_once_with(
            has=old_panel.get_by_text.return_value)

        page, panel, download = export_selection(self.candidate)
        panel.locator.assert_called_once_with(".ev-bar")
        page.get_by_text.assert_called_once_with("Operating point", exact=True)
        panel.get_by_text.assert_not_called()
        bars = panel.locator.return_value
        bars.filter.assert_called_once_with(has=page.get_by_text.return_value)
        toolbar = bars.filter.return_value
        toolbar.get_by_role.assert_called_once_with("button", name="Export JSON")
        download.assert_called_once_with(page, toolbar.get_by_role.return_value)


if __name__ == "__main__":
    unittest.main()
