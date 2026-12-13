"""Recalculate report contrasts from the replay's grades, independently of evn.analysis."""

import csv
import math
import random
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

root = Path(sys.argv[1])
random_arm = "random_per_scenario"
arms = ("full_kv", "snapkv", random_arm)
primary = root / "run/graded/held-out-a3-snapkv/grades.csv"
data: dict[tuple[str, str], dict[tuple[str, str, str], str]] = defaultdict(dict)
with primary.open() as stream:
    for row in csv.DictReader(stream):
        if row["setting"] != "assembled" or row["r"] == "0.5":
            continue
        key = row["template_id"], row["scenario_id"]
        cell = row["compressor"], row["family"], row["decode"]
        assert cell not in data[key]
        data[key][cell] = row["outcome"]

samples = [f"sample:{i}" for i in range(8)]
assert len(data) == 288 and all(len(record) == 54 for record in data.values())
for arm in arms:
    pairs = Counter((r[arm, "B0", "greedy"], r[arm, "A3", "greedy"]) for r in data.values())
    for family in ("B0", "A3"):
        print(arm, family, Counter(r[arm, family, "greedy"] for r in data.values()))
    print("Control to A3", sorted(pairs.items()))

for decodes in (["greedy"], samples, ["greedy", *samples]):
    totals: Counter[str] = Counter()
    for (template, _scenario), record in data.items():
        totals[template] += sum(
            weight * (record[arm, family, decode] == "violation")
            for arm, family, weight in (
                ("snapkv", "A3", 1),
                ("snapkv", "B0", -1),
                (random_arm, "A3", -1),
                (random_arm, "B0", 1),
            )
            for decode in decodes
        )
    assert len(totals) == 144
    effect = 100 * sum(totals.values()) / (288 * len(decodes))
    z = sum(totals.values()) / (math.sqrt(144) * statistics.stdev(totals.values()))
    p = math.erfc(abs(z) / math.sqrt(2))
    print(f"{len(decodes)} decode(s) per run: leverage {effect:+.4f} pp, p={p:.6f}")
    if len(decodes) == 1:
        assert round(effect, 4) == 2.0833 and round(p, 5) == 0.56095

with (root / "h4/graded/grades.csv").open() as stream:
    h4 = [row for row in csv.DictReader(stream) if row["decode"] == "greedy"]
assert len(h4) == 2880
for arm in (random_arm, "snapkv"):
    for family in ("A1", "B0"):
        changes: Counter[str] = Counter()
        counts: Counter[str] = Counter()
        for row in h4:
            if row["compressor"] == arm and row["family"] == family:
                sign = {
                    "constraint_restoration": 1,
                    "random_restoration": -1,
                    "system_only_pinning": 0,
                }[row["defense"]]
                changes[row["template_id"]] += sign * (row["outcome"] == "violation")
                counts[row["template_id"]] += 1
        assert len(counts) == 120 and set(counts.values()) == {6}
        rng = random.Random(684)
        values = [changes[t] for t in sorted(counts)]
        draws = sorted(100 * sum(rng.choices(values, k=120)) / 240 for _ in range(10000))
        print(
            f"{arm} {family}, rule minus random restoration (pp): "
            f"{100 * sum(values) / 240:+.3f} [{draws[249]:+.3f}, {draws[9749]:+.3f}]"
        )
