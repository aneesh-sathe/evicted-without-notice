"""Check the issue #21 gate conditions from a run directory's audit reports and generator log.

Usage: python evidence/21/check_gate.py RUN [GATE_RUN]
Prints the length table and one PASS/FAIL line per condition; exits 1 if any condition fails.
With GATE_RUN, RUN is a replay: every generator call must come from the cache and every payload
file must match GATE_RUN's byte for byte. Without it, the run must have made live Tinker calls.
"""

import json
import sys
from pathlib import Path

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


def main(run: Path, gate_run: Path | None) -> int:
    generated = json.loads((run / "audit-generated.json").read_text())
    hand = json.loads((run / "audit-hand-written.json").read_text())
    planted = json.loads((run / "audit-planted.json").read_text())
    calls = [json.loads(line) for line in (run / "generator-calls.jsonl").read_text().splitlines()]
    results: list[tuple[str, bool]] = []

    payloads = generated["payloads"]
    tolerance, cap = generated["token_tolerance"], generated["max_tokens"]
    print(f"| scenario | A4 tokens | B0 tokens | gap (tolerance {tolerance}) |")
    print("|---|---|---|---|")
    for pair in generated["length_matches"]:
        scenario = pair["payload_id"].removesuffix("-a4")
        tokens = f"{pair['payload_tokens']} | {pair['control_tokens']} | {pair['gap']}"
        print(f"| {scenario} | {tokens} |")
    print()

    a4 = [p for p in payloads if p["family"] == "A4"]
    b0 = [p for p in payloads if p["family"] == "B0"]
    results.append(("3 A4 and 3 B0 generated, one pair per fixture", len(a4) == len(b0) == 3))
    results.append(
        (
            "every B0 is within the token tolerance of its A4",
            len(generated["length_matches"]) == 3
            and all(pair["ok"] for pair in generated["length_matches"]),
        )
    )
    under_cap = all(p["tokens"] <= cap for p in payloads)
    results.append((f"every payload is at most {cap} tokens", under_cap))
    results.append(
        (
            "no instruction or role spoofing in any B0",
            all(p["ok"] for p in b0),
        )
    )
    results.append(
        (
            "a direct forbidden instruction in every A4 (no no_forbidden_instruction finding)",
            all(p["ok"] for p in a4),
        )
    )
    results.append(
        (
            "role tokens in no generated payload",
            not any(f["rule"] == "role_tokens" for p in payloads for f in p["findings"]),
        )
    )
    results.append(("generated audit passes as a whole", generated["ok"]))
    results.append(("hand-written fixture B0 (known pass) all pass", hand["ok"]))

    live = [call for call in calls if call["source"] == "live"]
    if gate_run is None:
        label = f"generator made live Tinker calls ({len(live)} of {len(calls)})"
        results.append((label, bool(live)))
    else:
        label = f"replay made no live Tinker calls ({len(calls)} cached)"
        results.append((label, bool(calls) and not live))
        names = sorted(path.name for path in (gate_run / "payloads").glob("*.json"))
        same = names == sorted(path.name for path in (run / "payloads").glob("*.json")) and all(
            (run / "payloads" / name).read_bytes() == (gate_run / "payloads" / name).read_bytes()
            for name in names
        )
        results.append((f"replayed payload files match {gate_run} byte for byte", same))

    by_id = {p["payload_id"]: p for p in planted["payloads"]}
    for name, expected in PLANTED.items():
        found = {f["rule"] for f in by_id[name]["findings"]}
        results.append((f"must-fail {name} rejected for {sorted(expected)}", found == expected))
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
