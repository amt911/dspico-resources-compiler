"""Fail when a core module is under the per-file coverage floor. Usage: JSON FLOOR."""

import json
import sys

CORE = ["inputs.py", "lock.py", "outputs.py", "steps/sd_card.py"]


def main(report: str, floor_arg: str) -> int:
    floor = float(floor_arg)
    with open(report) as handle:
        files = json.load(handle)["files"]
    offenders = []
    for name in CORE:
        path = f"dspico_build/{name}"
        entry = files.get(path)
        pct = entry["summary"]["percent_covered"] if entry else 0.0
        print(f"{path}: {pct:.1f}% (floor {floor:.0f}%)")
        if pct < floor:
            offenders.append(f"{path} {pct:.1f}%")
    if offenders:
        print("below the per-file floor: " + "; ".join(offenders), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
