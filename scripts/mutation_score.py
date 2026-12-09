"""Mutation score from `mutmut results --all true`. Usage: mutation_score.py RESULTS FLOOR.

score = killed / (total - skipped); timeouts are reported separately and are not kills.
"""

import collections
import sys


def main(results: str, floor_arg: str) -> int:
    floor = float(floor_arg)
    counts: collections.Counter[str] = collections.Counter()
    with open(results) as handle:
        for line in handle:
            if ": " in line:
                counts[line.strip().rsplit(": ", 1)[1]] += 1
    total = sum(counts.values())
    denominator = total - counts["skipped"]
    score = 100.0 * counts["killed"] / denominator if denominator else 0.0
    print(f"mutants={total} by status: {dict(counts)}")
    print(f"timeouts (not kills): {counts['timeout']}")
    print(f"mutation score = {score:.1f}% (floor {floor:.0f}%)")
    return 0 if score >= floor else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
