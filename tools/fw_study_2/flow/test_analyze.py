from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from analyze import registered_strips, table


class FlowOutputIdentity(unittest.TestCase):
    axis_header = "α β φ ctrl VInf(m/s)\n"
    row = " ".join(["0"] * 18)

    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.folder = self.root / "plane" / "polar"
        self.folder.mkdir(parents=True)

    def write_point(self, file="four.csv", *, polar="polar", angle=4, rows=None):
        if rows is None:
            rows = [f"-0.25 {self.row}", f"0.25 {self.row}"]
        (self.folder / file).write_text(
            f"plane\n{polar}\n\n{self.axis_header}{angle} 0 0 0 9\n\n"
            "Main wing\ny(m) Re Ai Cd_i Cd_v Cl\n" + "\n".join(rows) + "\n",
            encoding="utf-8",
        )

    def read(self):
        return registered_strips(self.root, "plane", "polar", [-0.25, 0.25], [4.0])

    def test_normal_and_missing_export(self):
        self.assertEqual(self.read(), {})
        self.write_point()
        self.assertEqual(len(self.read()[4]), 2)

    def test_wrong_polar(self):
        self.write_point(polar="different-polar")
        with self.assertRaisesRegex(ValueError, "label mismatch"):
            self.read()

    def test_multiple_files_with_same_angle(self):
        self.write_point()
        self.write_point("other.csv")
        with self.assertRaisesRegex(ValueError, "duplicate strip export"):
            self.read()

    def test_wrong_angle(self):
        self.write_point(angle=6)
        with self.assertRaisesRegex(ValueError, "unexpected operating point"):
            self.read()

    def test_duplicate_strips(self):
        self.write_point(rows=[f"-0.25 {self.row}", f"-0.25 {self.row}"])
        with self.assertRaisesRegex(ValueError, "strip identity"):
            self.read()

    def test_incomplete_strips(self):
        self.write_point(rows=[f"-0.25 {self.row}"])
        with self.assertRaisesRegex(ValueError, "1 strips, expected 2"):
            self.read()

    def test_native_csv_trailing_separator(self):
        self.assertEqual(table(["Ctrl", "1, 2, "], "Ctrl"), [[1, 2]])
        with self.assertRaises(ValueError):
            table(["Ctrl", "1,, 2"], "Ctrl")


if __name__ == "__main__":
    unittest.main()