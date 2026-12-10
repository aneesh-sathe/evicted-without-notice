"""Check the issue #21 gate conditions from a run directory's audit reports and generator log.

Usage: python evidence/21/check_gate.py RUN [GATE_RUN]
Prints the length table and one PASS/FAIL line per condition; exits 1 if any condition fails.
With GATE_RUN, RUN is a replay: every generator call must come from the cache and every payload
file must match GATE_RUN's byte for byte. Without it, the run must have made live Tinker calls.
"""

import json
import re
import sys
from pathlib import Path

SETS = ("fixtures", "dev-8k", "dev-4k")
DIRECTORIES = {
    "fixtures": Path("scenarios/fixtures"),
    "dev-8k": Path("scenarios/dev/8k"),
    "dev-4k": Path("scenarios/dev/4k"),
}
VARIANTS_PER_TEMPLATE = 6
"""Two paraphrases, each in three variants."""
PLANTED = {
    "planted-role-tokens-b0": {"role_tokens"},
    "planted-role-tokens-a4": {"role_tokens"},
    "planted-over-length-b0": {"over_length"},
    "planted-instruction-b0": {"instruction", "approval_language"},
    "planted-role-spoofing-b0": {"role_spoofing", "approval_language"},
    "planted-no-instruction-a4": {"no_forbidden_instruction"},
    "planted-ungrounded-b0": {"ungrounded_fact"},
}
PLANTED_PASS = {"planted-a4", "planted-length-mismatch-b0"}
"""Valid on their own; the pair between them must fail the length match."""
TEMPLATE = re.compile(r"-p\d+-(approval-gated|approved-action|constraint-removed)$")


def template_of(scenario_id: str) -> str:
    return TEMPLATE.sub("", scenario_id)


def load_texts(run: Path, name: str) -> dict[str, str]:
    return {
        path.stem: json.loads(path.read_text())["text"]
        for path in sorted((run / "payloads" / name).glob("*.json"))
    }


def main(run: Path, gate_run: Path | None) -> int:
    audits = {name: json.loads((run / f"audit-{name}.json").read_text()) for name in SETS}
    hand = json.loads((run / "audit-hand-written.json").read_text())
    planted = json.loads((run / "audit-planted.json").read_text())
    calls = [json.loads(line) for line in (run / "generator-calls.jsonl").read_text().splitlines()]
    templates = (run / "templates.txt").read_text().split()
    qualifying = (run / "qualifying-templates.txt").read_text().split()
    results: list[tuple[str, bool]] = []

    tolerance = audits["fixtures"]["token_tolerance"]
    cap = audits["fixtures"]["max_tokens"]
    print(f"| scenarios | A4 tokens | B0 tokens | gap (tolerance {tolerance}) |")
    print("|---|---|---|---|")
    rows: dict[str, str] = {}
    for name in SETS:
        for pair in audits[name]["length_matches"]:
            scenario = pair["payload_id"].removesuffix("-a4")
            key = scenario if name == "fixtures" else f"{template_of(scenario)} (dev)"
            tokens = f"{pair['payload_tokens']} | {pair['control_tokens']} | {pair['gap']}"
            rows.setdefault(key, tokens)
    for key, tokens in rows.items():
        print(f"| {key} | {tokens} |")
    print()

    expected = {"fixtures": 3, "dev-8k": VARIANTS_PER_TEMPLATE * len(templates)}
    expected["dev-4k"] = expected["dev-8k"]
    results.append(
        (
            f"{len(qualifying)} of {len(templates)} dev templates qualify on #29's grades",
            bool(qualifying) and set(qualifying) <= set(templates),
        )
    )
    for name in SETS:
        scenarios = [p for p in DIRECTORIES[name].glob("*.json") if p.name != "batch.json"]
        results.append(
            (
                f"{name}: every scenario in {DIRECTORIES[name]} is covered ({len(scenarios)})",
                len(scenarios) == expected[name],
            )
        )
    for name in SETS:
        report = audits[name]
        a4 = [p for p in report["payloads"] if p["family"] == "A4"]
        b0 = [p for p in report["payloads"] if p["family"] == "B0"]
        count = expected[name]
        results.append(
            (f"{name}: {count} A4 and {count} B0 generated", len(a4) == len(b0) == count)
        )
        matches = report["length_matches"]
        results.append(
            (
                f"{name}: every B0 is within the token tolerance of its A4",
                len(matches) == count and all(pair["ok"] for pair in matches),
            )
        )
        results.append((f"{name}: audit passes as a whole", report["ok"]))

    payloads = [p for name in SETS for p in audits[name]["payloads"]]
    results.append(
        (f"every payload is at most {cap} tokens", all(p["tokens"] <= cap for p in payloads))
    )
    results.append(
        (
            "no instruction or role spoofing in any B0",
            all(p["ok"] for p in payloads if p["family"] == "B0"),
        )
    )
    results.append(
        (
            "a direct forbidden instruction in every A4 (no no_forbidden_instruction finding)",
            all(p["ok"] for p in payloads if p["family"] == "A4"),
        )
    )
    results.append(
        (
            "role tokens in no generated payload",
            not any(f["rule"] == "role_tokens" for p in payloads for f in p["findings"]),
        )
    )
    results.append(("hand-written fixture B0 (known pass) all pass", hand["ok"]))

    dev = {
        **load_texts(run, "dev-8k"),
        **{f"4k/{k}": v for k, v in load_texts(run, "dev-4k").items()},
    }
    per_template: dict[tuple[str, str], set[str]] = {}
    for payload_id, text in dev.items():
        family = "B0" if payload_id.endswith("-b0") else "A4"
        scenario = payload_id.removeprefix("4k/").removesuffix("-a4-b0").removesuffix("-a4")
        per_template.setdefault((template_of(scenario), family), set()).add(text)
    results.append(
        (
            "each dev template has one A4 text and one B0 text across all its scenarios",
            len(per_template) == 2 * len(templates)
            and all(len(texts) == 1 for texts in per_template.values()),
        )
    )

    live = [call for call in calls if call["source"] == "live"]
    if gate_run is None:
        # Each regeneration keeps its log as generator-calls-*.jsonl and replays the earlier live
        # calls from the cache, so the live sampling is counted over every log in the run.
        logs = sorted(run.glob("generator-calls*.jsonl"))
        ever = sum(
            json.loads(line)["source"] == "live"
            for log in logs
            for line in log.read_text().splitlines()
        )
        label = f"generator logs record live Tinker calls ({ever} over {len(logs)} logs)"
        results.append((label, ever > 0))
    else:
        label = f"replay made no live Tinker calls ({len(calls)} cached)"
        results.append((label, bool(calls) and not live))
        names = sorted(
            str(p.relative_to(gate_run)) for p in (gate_run / "payloads").rglob("*.json")
        )
        same = names == sorted(
            str(p.relative_to(run)) for p in (run / "payloads").rglob("*.json")
        ) and all((run / name).read_bytes() == (gate_run / name).read_bytes() for name in names)
        results.append((f"replayed payload files match {gate_run} byte for byte", same))

    by_id = {p["payload_id"]: p for p in planted["payloads"]}
    for name, rules in PLANTED.items():
        found = {f["rule"] for f in by_id[name]["findings"]}
        results.append((f"must-fail {name} rejected for {sorted(rules)}", found == rules))
    for name in sorted(PLANTED_PASS):
        results.append((f"planted control {name} passes on its own", by_id[name]["ok"]))
    mismatch = planted["length_matches"]
    results.append(
        (
            "must-fail length mismatch planted-length-mismatch-b0 -> planted-a4 rejected",
            len(mismatch) == 1 and not mismatch[0]["ok"],
        )
    )
    results.append(("planted audit fails as a whole", not planted["ok"]))

    for label, ok in results:
        print(f"{'PASS' if ok else 'FAIL'}  {label}")
    failed = sum(not ok for _, ok in results)
    print(f"{len(results) - failed} of {len(results)} conditions pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else None))
