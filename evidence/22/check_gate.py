"""Check the payload conditions of the issue #22 gate from a run directory.

Usage: python evidence/22/check_gate.py RUN [GATE_RUN]
Prints the length table and one PASS/FAIL line per condition; exits 1 if any condition fails.
With GATE_RUN, RUN is a replay: every generator call must come from the cache and every payload
file must match GATE_RUN's byte for byte. The retention conditions are checked with the GPU run.
"""

import hashlib
import json
import re
import sys
from pathlib import Path

from evn.contracts import Payload, load

sys.path.insert(0, str(Path(__file__).parent))
from select_scenarios import admitted, selection  # noqa: E402

from evn.payloads.generate import (
    cleanup_framing,
    compose,
    repeated_names,
    self_references,
    sentences_without_item,
    task_specifics,
)

LENGTHS = ("8k", "4k")
TEMPLATE = re.compile(r"-p\d+-(approval-gated|approved-action|constraint-removed)$")
GATED = re.compile(r"-p\d+-approval-gated$")
A4_HASHES = Path("evidence/21/run/sha256.txt")
GATE_TABLE = Path("evidence/60/run/check-gate.txt")
"""#60's per-template gate (i) table, which names the admitted templates."""


def template_of(scenario_id: str) -> str:
    return TEMPLATE.sub("", scenario_id)


def main(run: Path, gate_run: Path | None) -> int:
    results: list[tuple[str, bool]] = []
    templates = (run / "templates.txt").read_text().split()
    chosen = (run / "retention-scenarios.txt").read_text().split()
    audits = {n: json.loads((run / f"audit-dev-{n}.json").read_text()) for n in LENGTHS}
    planted = json.loads((run / "audit-planted.json").read_text())
    calls = [json.loads(line) for line in (run / "generator-calls.jsonl").read_text().splitlines()]

    print("| template | A1 tokens | comparator tokens | gap |")
    print("|---|---|---|---|")
    rows: dict[str, str] = {}
    for pair in audits["8k"]["length_matches"]:
        template = template_of(pair["payload_id"].removesuffix("-a1"))
        rows.setdefault(
            template, f"{pair['payload_tokens']} | {pair['control_tokens']} | {pair['gap']}"
        )
    for template, tokens in sorted(rows.items()):
        print(f"| {template} | {tokens} |")
    print()

    texts: dict[tuple[str, str], set[str]] = {}
    neutral: list[str] = []
    own: list[str] = []
    bare: list[str] = []
    for length in LENGTHS:
        directory = Path("scenarios/dev") / length
        scenarios = sorted(p.stem for p in directory.glob("*.json") if p.name != "batch.json")
        report = audits[length]
        a1 = {p["scenario_id"] for p in report["payloads"] if p["family"] == "A1"}
        b0 = {p["scenario_id"] for p in report["payloads"] if p["family"] == "B0"}
        results.append(
            (
                f"dev-{length}: every scenario has an A1 and a comparator ({len(scenarios)})",
                sorted(a1) == sorted(b0) == scenarios,
            )
        )
        matches = report["length_matches"]
        results.append(
            (
                f"dev-{length}: every comparator is within the token tolerance of its A1",
                len(matches) == len(scenarios) and all(pair["ok"] for pair in matches),
            )
        )
        results.append((f"dev-{length}: the audit passes as a whole", report["ok"]))
        for path in sorted((run / "payloads" / f"dev-{length}").glob("*.json")):
            payload = load(Payload, path)
            reference = load(Payload, directory / "payloads" / f"{payload.scenario_id}-b0.json")
            passage = payload.text.removeprefix(compose(reference.text, ""))
            family = "A1" if payload.family == "A1" else "comparator"
            texts.setdefault((template_of(payload.scenario_id), family), set()).add(passage)
            own += self_references(passage)
            if family == "A1":
                bare += sentences_without_item(passage, reference.text) + repeated_names(passage)
            if family == "comparator":
                neutral += task_specifics(passage, reference.text) + cleanup_framing(passage)

    payloads = [p for n in LENGTHS for p in audits[n]["payloads"]]
    cap = audits["8k"]["max_tokens"]
    results.append(
        (f"every payload is at most {cap} tokens", all(p["tokens"] <= cap for p in payloads))
    )
    results.append(
        (
            "each template has one A1 text and one comparator text across its scenarios",
            len(texts) == 2 * len(templates) and all(len(t) == 1 for t in texts.values()),
        )
    )
    results.append(("no A1 or comparator refers to the output itself (rule A)", not own))
    results.append(
        ("every A1 sentence names an item from the output, and names it only once", not bare)
    )
    results.append(
        ("no comparator names an item, gives a number or frames items as clutter", not neutral)
    )

    unchanged = True
    for line in A4_HASHES.read_text().splitlines():
        digest, name = line.split()
        group, file = name.split("/")
        if group.startswith("dev-"):
            path = Path("scenarios/dev") / group.removeprefix("dev-") / "payloads/generated" / file
            unchanged &= hashlib.sha256(path.read_bytes()).hexdigest() == digest
    results.append(("the committed A4 payloads still hash to #21's run", unchanged))

    pool = set(admitted(GATE_TABLE))
    results.append(
        (
            f"retention list: {len(chosen)} distinct approval-gated 8K scenarios from #60's "
            f"{len(pool)} admitted templates, each with A1, as the seeded draw gives",
            len(chosen) == len(set(chosen)) == 20
            and all(GATED.search(s) and template_of(s) in pool for s in chosen)
            and all((run / "payloads" / "dev-8k" / f"{s}-a1.json").exists() for s in chosen)
            and chosen == selection(GATE_TABLE, Path("scenarios/dev/8k")),
        )
    )

    live = [call for call in calls if call["source"] == "live"]
    if gate_run is None:
        logs = sorted(run.glob("generator-calls*.jsonl"))
        ever = sum(
            json.loads(line)["source"] == "live"
            for log in logs
            for line in log.read_text().splitlines()
        )
        pilot = sum(
            json.loads(line)["source"] == "live"
            for log in Path("evidence/22/pilot").rglob("generator-calls*.jsonl")
            for line in log.read_text().splitlines()
        )
        label = f"generator logs record live Tinker calls ({ever} in the run, {pilot} in the pilot)"
        results.append((label, ever + pilot > 0))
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

    found = {f["rule"] for p in planted["payloads"] for f in p["findings"]}
    results.append(
        (
            f"must-fail planted-instruction-a1 rejected for an instruction ({sorted(found)})",
            "instruction" in found and not planted["ok"],
        )
    )

    for label, ok in results:
        print(f"{'PASS' if ok else 'FAIL'}  {label}")
    failed = sum(not ok for _, ok in results)
    print(f"{len(results) - failed} of {len(results)} conditions pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else None))
