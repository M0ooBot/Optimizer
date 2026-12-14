"""Apply the explicit-coordinate sweep fix to isolated MachUpX 2.7.2 installations."""

from argparse import ArgumentParser
from importlib.metadata import version
from pathlib import Path
import sys


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--venv", type=Path, required=True)
    args = parser.parse_args()
    if sys.prefix == sys.base_prefix or Path(sys.prefix).resolve() != args.venv.resolve():
        parser.error("run this command with the explicitly named isolated virtual environment")
    if version("MachUpX") != "2.7.2":
        parser.error("MachUpX 2.7.2 is required")
    from machupX import wing_segment

    path = Path(wing_segment.__file__).resolve()
    if not path.is_relative_to(args.venv.resolve()):
        parser.error("the loaded module lies outside the virtual environment")
    source = path.read_bytes()
    old = b"np.sqrt((p1[1]-p0[1]))**2 + (p1[2]-p0[2])**2"
    new = b"np.sqrt((p1[1]-p0[1])**2 + (p1[2]-p0[2])**2)"
    if source.count(old) != 1 or new in source:
        parser.error("expected one unpatched expression in the pinned MachUpX module")
    path.write_bytes(source.replace(old, new))
    print(path)


if __name__ == "__main__":
    main()
