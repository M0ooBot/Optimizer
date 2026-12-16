"""Guard one corrected B19 study request with the sibling resource observer."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from launch_pilot import require, supervise  # noqa: E402


MODES = ("ordinary", "publication-full", "publication-sink")
# The study controller can take 60 seconds to drain and another five after escalation.
CONTROLLER_GRACE_S = 75


def launch(args):
    require((args.study_root is None) == (args.mode == "ordinary"),
            "Only publication controls need the marked study root")
    plan = args.plan.read_bytes()
    require(sha256(plan).hexdigest() == args.expected_plan_sha256
            and json.loads(plan).get("study_mode") == args.mode,
            "Study plan digest or mode differs from the reviewed request")
    controller_args = ["--mode", args.mode, "--plan", str(args.plan), "--plan-sha256", args.expected_plan_sha256,
                       "--output", str(args.output)]
    if args.study_root is not None:
        controller_args.extend(("--study-root", str(args.study_root)))
    supervise(args, HERE.parent / "study" / "api_driver.py", controller_args, "--study-gate-fd",
              controller_grace_s=CONTROLLER_GRACE_S)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--mode", choices=MODES, required=True)
    parser.add_argument("--study-root", type=Path)
    parser.add_argument("--expected-plan-sha256", required=True)
    parser.add_argument("--observer-cpu", type=int, required=True)
    parser.add_argument("--samples", type=Path, required=True)
    parser.add_argument("--disk-tmp", type=Path, required=True)
    launch(parser.parse_args())


if __name__ == "__main__":
    main()
