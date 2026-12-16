"""Bind one generated stock B19 pilot plan to a private study mode."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from api_driver import MODES, approved_plan, transport


def bind_mode(source, output, mode):
    plan = json.loads(source.read_bytes())
    transport.require(mode in MODES and "study_mode" not in plan,
                      "Start with an unbound generated B19 pilot plan")
    plan["study_mode"] = mode
    raw = transport.canonical(plan) + b"\n"
    pin = sha256(raw).hexdigest()
    file = NamedTemporaryFile(dir=output.resolve().parent, suffix=".json", delete=False)
    candidate = Path(file.name)
    try:
        with file:
            file.write(raw)
        approved_plan(candidate, pin, mode)
        transport.save(output, raw)
    finally:
        candidate.unlink()
    return pin


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--mode", required=True, choices=MODES)
    args = parser.parse_args()
    print(bind_mode(args.source, args.output, args.mode))


if __name__ == "__main__":
    main()
