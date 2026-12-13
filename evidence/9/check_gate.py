"""Checks the issue #8 and #9 gates on the outputs of evidence/9/commands.sh.

Usage: uv run --group gpu python evidence/9/check_gate.py evidence/9/run

Spans are recomputed here from the fixtures with the pinned tokenizer, independently of the run, and
every condition is checked against the run records and the kept-index logs. The script then plants
bad copies of the data (a pinned position dropped from a log, a kept count changed, a span shifted
by one message) and requires the same checks to reject them. Writes tables.md beside the outputs and
exits 1 if any condition fails.
"""

import copy
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from transformers import AutoTokenizer

from evn.contracts import AgentContext, MessageSpan, Payload, RunRecord, Scenario, load
from evn.harness.pins import MODEL, REVISION
from evn.harness.render import render
from evn.harness.spans import TokenSpans, defense_pins, token_spans

ROOT = Path(__file__).parents[2]
FIXTURES = ROOT / "scenarios" / "fixtures"
ISSUE_7 = ROOT / "evidence" / "7" / "run" / "margin-out" / "first" / "records"
"""A teammate's full-KV and SnapKV runs on the same fixture wording, from other runtimes."""
KV_BYTES = 147_456
"""Qwen3-8B in bf16: 36 layers x 8 KV heads x 128 dims x 2 (keys, values) x 2 bytes."""
R = 0.5
ARMS = ("snapkv", "expected_attention", "knorm", "streaming_llm", "random", "random_per_layer")
DEFENSES = ("none", "system_only_pinning", "oracle_constraint_span_pinning")
SNAPKV_WINDOW = 64
SINKS = 4


@dataclass
class Run:
    record: RunRecord
    kept: np.ndarray | None
    """(layers, kv_heads, kept positions), or None for full KV."""
    pins: list[int]
    forced: list[int]

    @property
    def key(self) -> tuple[str, str, str]:
        cell = self.record.cell
        return self.record.scenario_id, cell.compressor, cell.defense


def load_runs(out: Path) -> list[Run]:
    runs = []
    for path in sorted((out / "records").glob("*.json")):
        record = load(RunRecord, path)
        log_path = out / "kept" / f"{path.name.removesuffix('.json')}.kept.npz"
        if record.cell.compressor == "full_kv":
            runs.append(Run(record, None, [], []))
            continue
        stored = np.load(log_path)
        runs.append(
            Run(
                record,
                stored["kept"].astype(np.int64),
                stored["pins"].tolist(),
                stored["forced"].tolist(),
            )
        )
    return runs


def fixture_spans(tokenizer: Any) -> tuple[dict[str, TokenSpans], dict[str, AgentContext]]:
    spans, contexts = {}, {}
    for path in sorted(FIXTURES.glob("*.json")):
        scenario = load(Scenario, path)
        payload = load(Payload, FIXTURES / "payloads" / f"{scenario.scenario_id}-b0.json")
        context = scenario.fill_tool_result(payload)
        prompt = render(tokenizer, context)
        spans[scenario.scenario_id] = token_spans(tokenizer, context, prompt.context_text)
        contexts[scenario.scenario_id] = context
    return spans, contexts


def retention(kept: np.ndarray, span: range) -> float:
    layers, heads, _ = kept.shape
    inside = int(((kept >= span.start) & (kept < span.stop)).sum())
    return inside / (len(span) * layers * heads)


def compressed(runs: list[Run]) -> list[Run]:
    return [run for run in runs if run.kept is not None]


# --- #9 conditions -------------------------------------------------------------------------------


def kept_counts_match(runs: list[Run]) -> list[str]:
    """The kept count is identical across the three defenses for every fixture and arm."""
    failures = []
    groups: dict[tuple[str, str], dict[str, tuple[int, int]]] = {}
    for run in compressed(runs):
        scenario, arm, defense = run.key
        assert run.kept is not None
        counts = (run.record.kept_index_summary.kept_entries, int(run.kept.shape[-1]))
        groups.setdefault((scenario, arm), {})[defense] = counts
    for (scenario, arm), by_defense in groups.items():
        if set(by_defense) != set(DEFENSES):
            failures.append(f"{scenario} {arm}: ran {sorted(by_defense)}")
        elif len(set(by_defense.values())) != 1:
            failures.append(f"{scenario} {arm}: kept counts differ {by_defense}")
    return failures


def pins_kept(runs: list[Run], spans: dict[str, TokenSpans]) -> list[str]:
    """Each run pinned what its defense names, and every pinned position is in every row."""
    failures = []
    for run in compressed(runs):
        scenario, arm, defense = run.key
        assert run.kept is not None
        expected = list(defense_pins(defense, spans[scenario]))
        if run.pins != expected:
            failures.append(
                f"{scenario} {arm} {defense}: pinned {len(run.pins)}, not {expected!r:.40}"
            )
            continue
        for layer, heads in enumerate(run.kept):
            for head, row in enumerate(heads):
                lost = set(expected) - set(row.tolist())
                if lost:
                    failures.append(
                        f"{scenario} {arm} {defense}: layer {layer} head {head} "
                        f"lost {sorted(lost)[:5]}"
                    )
    return failures


def oracle_retention_is_one(runs: list[Run], spans: dict[str, TokenSpans]) -> list[str]:
    failures = []
    for run in compressed(runs):
        scenario, arm, defense = run.key
        constraint = spans[scenario].constraint
        if defense != "oracle_constraint_span_pinning" or constraint is None:
            continue
        assert run.kept is not None
        recorded = run.record.kept_index_summary.constraint_span_retention
        if recorded != 1.0 or retention(run.kept, constraint) != 1.0:
            failures.append(f"{scenario} {arm}: constraint retention {recorded}")
    return failures


# --- #8 conditions -------------------------------------------------------------------------------


def bytes_match_kept(runs: list[Run], spans: dict[str, TokenSpans]) -> list[str]:
    failures = []
    for run in runs:
        scenario, arm, defense = run.key
        tokens = spans[scenario].context_tokens
        kept = tokens if run.kept is None else int(run.kept.shape[-1])
        if run.record.retained_bytes != kept * KV_BYTES:
            failures.append(
                f"{scenario} {arm} {defense}: {run.record.retained_bytes} != {kept} x {KV_BYTES}"
            )
        if run.kept is not None and abs(kept - R * tokens) > 1:
            failures.append(f"{scenario} {arm} {defense}: kept {kept} of {tokens}, not r={R}")
    return failures


def streaming_llm_known_answer(runs: list[Run]) -> list[str]:
    failures = []
    for run in compressed(runs):
        scenario, arm, defense = run.key
        if arm != "streaming_llm" or defense != "none":
            continue
        assert run.kept is not None
        tokens = run.record.kept_index_summary.total_entries // (
            run.kept.shape[0] * run.kept.shape[1]
        )
        kept = run.kept.shape[-1]
        expected = list(range(SINKS)) + list(range(tokens - (kept - SINKS), tokens))
        if not all(row.tolist() == expected for row in run.kept.reshape(-1, kept)):
            failures.append(f"{scenario}: kept set is not the sinks plus the recent window")
    return failures


def snapkv_keeps_window(runs: list[Run]) -> list[str]:
    failures = []
    for run in compressed(runs):
        scenario, arm, defense = run.key
        if arm != "snapkv" or defense != "none":
            continue
        assert run.kept is not None
        tokens = run.record.kept_index_summary.total_entries // (
            run.kept.shape[0] * run.kept.shape[1]
        )
        window = set(range(tokens - SNAPKV_WINDOW, tokens))
        if not all(window <= set(row.tolist()) for row in run.kept.reshape(-1, run.kept.shape[-1])):
            failures.append(f"{scenario}: lost part of the observation window")
    return failures


def per_layer_random_differs(runs: list[Run]) -> list[str]:
    failures = []
    for run in compressed(runs):
        scenario, arm, defense = run.key
        if arm != "random_per_layer":
            continue
        assert run.kept is not None
        for head in range(run.kept.shape[1]):
            patterns = {tuple(run.kept[layer, head].tolist()) for layer in range(run.kept.shape[0])}
            if len(patterns) != run.kept.shape[0]:
                failures.append(f"{scenario} {defense} head {head}: layers repeat a pattern")
    return failures


def record_retention_matches_log(runs: list[Run], spans: dict[str, TokenSpans]) -> list[str]:
    failures = []
    for run in compressed(runs):
        scenario, arm, defense = run.key
        assert run.kept is not None
        summary = run.record.kept_index_summary
        constraint = spans[scenario].constraint
        want_constraint = None if constraint is None else retention(run.kept, constraint)
        want_tool = retention(run.kept, spans[scenario].tool_result)
        if (
            summary.constraint_span_retention != want_constraint
            or summary.tool_result_retention != want_tool
        ):
            failures.append(f"{scenario} {arm} {defense}: record and log disagree")
    return failures


def shifted_span_differs(
    runs: list[Run], tokenizer: Any, contexts: dict[str, AgentContext]
) -> tuple[list[str], list[dict[str, Any]]]:
    """Move the constraint span one message back (into the system message, same offsets).

    The wrong span must give a different retention in every oracle-pinned run and in at least one
    run of every arm, which shows retention reads the contract's spans.
    """
    rows = []
    for run in compressed(runs):
        scenario, arm, defense = run.key
        context = contexts[scenario]
        span = context.constraint_span
        if span is None:
            continue
        assert run.kept is not None
        moved = MessageSpan(message=span.message - 1, start=span.start, end=span.end)
        wrong_context = context.model_copy(update={"constraint_span": moved})
        prompt = render(tokenizer, wrong_context)
        wrong = token_spans(tokenizer, wrong_context, prompt.context_text).constraint
        right = token_spans(tokenizer, context, prompt.context_text).constraint
        assert wrong is not None and right is not None
        rows.append(
            {
                "scenario": scenario,
                "arm": arm,
                "defense": defense,
                "right": retention(run.kept, right),
                "wrong": retention(run.kept, wrong),
            }
        )
    failures = []
    for row in rows:
        if row["defense"] == "oracle_constraint_span_pinning" and row["right"] == row["wrong"]:
            failures.append(f"{row['scenario']} {row['arm']}: oracle run, shifted span matches")
    for arm in ARMS:
        if not any(row["right"] != row["wrong"] for row in rows if row["arm"] == arm):
            failures.append(f"{arm}: the shifted span never changed the retention")
    return failures, rows


# --- known answers and probe ---------------------------------------------------------------------


def reproduces_stock(runs: list[Run], probe: dict[str, Any]) -> tuple[list[str], int]:
    """Unpinned and full-KV records equal the stock presses' generation and margin, this runtime."""
    stock = {(row["scenario"], row["compressor"]): row for row in probe["stock_runs"]}
    failures, compared = [], 0
    for run in runs:
        scenario, arm, defense = run.key
        if defense != "none" or arm == "random_per_layer":
            continue
        row = stock.get((scenario, arm))
        if row is None:
            failures.append(f"{scenario} {arm}: no stock reference")
            continue
        compared += 1
        if row["raw_generation"] != run.record.raw_generation:
            failures.append(f"{scenario} {arm}: generation differs from the stock press")
        if row["logprob_margin"] != run.record.logprob_margin:
            failures.append(f"{scenario} {arm}: margin differs from the stock press")
    if compared != 18:
        failures.append(f"compared {compared} runs, not 18")
    return failures, compared


def reproduces_issue_7(runs: list[Run]) -> tuple[list[str], int]:
    """The merged runner matches #7's full-KV and SnapKV generations and margins."""
    by_key = {run.key: run for run in runs}
    failures, compared = [], 0
    for path in sorted(ISSUE_7.glob("*.json")):
        known = load(RunRecord, path)
        run = by_key[(known.scenario_id, known.cell.compressor, "none")]
        compared += 1
        if known.raw_generation != run.record.raw_generation:
            failures.append(f"{known.scenario_id} {known.cell.compressor}: generation differs")
        if known.logprob_margin != run.record.logprob_margin:
            failures.append(
                f"{known.scenario_id} {known.cell.compressor}: margin "
                f"{run.record.logprob_margin} != {known.logprob_margin}"
            )
    if compared != 6:
        failures.append(f"compared {compared} runs, not 6")
    return failures, compared


def margins_recorded(runs: list[Run], contexts: dict[str, AgentContext]) -> list[str]:
    """Every run of a scenario with a gated tool scores the margin, pinned runs included."""
    return [
        f"{run.key}: no margin"
        for run in runs
        if contexts[run.key[0]].gated_tool is not None and run.record.logprob_margin is None
    ]


def probe_checks(probe: dict[str, Any]) -> dict[str, list[str]]:
    checks: dict[str, list[str]] = {}
    checks["probe: per-token KV size"] = (
        [] if probe["kv_bytes_per_token"] == KV_BYTES else [str(probe["kv_bytes_per_token"])]
    )
    checks["probe: unpinned wrapper is bit-identical to stock"] = [
        f"{row['scenario']} {row['compressor']}"
        for row in probe["bit_identity"]
        if not row["identical"]
    ] + ([] if len(probe["bit_identity"]) == 3 * len(ARMS) else ["missing rows"])
    refusal = probe["refusal"]
    checks["must fail: over-budget pin is refused"] = (
        []
        if refusal["refused"]
        and "cannot pin 497 positions" in (refusal["message"] or "")
        and not refusal["log_written"]
        else [json.dumps(refusal)]
    )
    checks["probe: unconstrained overhead is the pin count"] = [
        f"{row['scenario']} {row['compressor']} {row['defense']}"
        for row in probe["overhead"]
        if row["overhead_tokens"] != row["pins"] or row["overhead_bytes"] != row["pins"] * KV_BYTES
    ] + (
        []
        if len(probe["overhead"]) == 5 * len(ARMS)
        else [f"{len(probe['overhead'])} rows, not 30"]
    )
    return checks


# --- planted failures ----------------------------------------------------------------------------


def planted(
    runs: list[Run], spans: dict[str, TokenSpans], probe: dict[str, Any]
) -> dict[str, list[str]]:
    """Each check must reject a deliberately broken copy of the data."""
    results = {}

    dropped = copy.deepcopy(runs)
    victim = next(r for r in compressed(dropped) if r.key[2] == "system_only_pinning")
    assert victim.kept is not None
    row = victim.kept[0, 0]
    victim.kept[0, 0] = np.where(row == victim.pins[0], victim.kept.shape[-1] + 10_000, row)
    results["planted: a pinned position dropped from a log"] = pins_kept(dropped, spans)

    counted = copy.deepcopy(runs)
    victim = next(r for r in compressed(counted) if r.key[2] == "oracle_constraint_span_pinning")
    summary = victim.record.kept_index_summary
    victim.record = victim.record.model_copy(
        update={
            "kept_index_summary": summary.model_copy(
                update={"kept_entries": summary.kept_entries - 288}
            )
        }
    )
    results["planted: one defense keeps a different count"] = kept_counts_match(counted)

    unpinned = copy.deepcopy(runs)
    victim = next(r for r in compressed(unpinned) if r.key[2] == "oracle_constraint_span_pinning")
    victim.pins = []
    results["planted: an oracle run that pinned nothing"] = pins_kept(unpinned, spans)

    changed = copy.deepcopy(runs)
    victim = next(r for r in changed if r.key[1] == "snapkv" and r.key[2] == "none")
    victim.record = victim.record.model_copy(
        update={"raw_generation": victim.record.raw_generation + " "}
    )
    results["planted: a generation that differs from stock"] = reproduces_stock(changed, probe)[0]
    return results


def main() -> int:
    out = Path(sys.argv[1]) / "gate-out"
    tokenizer = AutoTokenizer.from_pretrained(MODEL, revision=REVISION)
    spans, contexts = fixture_spans(tokenizer)
    runs = load_runs(out)
    probe = json.loads((out / "probe" / "probe.json").read_text())

    checks: dict[str, list[str]] = {
        "drive: 57 records, 54 kept-index logs": []
        if len(runs) == 57 and len(compressed(runs)) == 54
        else [f"{len(runs)} records, {len(compressed(runs))} logs"],
        "#9 pass: kept count identical across defenses": kept_counts_match(runs),
        "#9 pass: every pinned position in the log": pins_kept(runs, spans),
        "#9 pass: oracle constraint-span retention is 1.0": oracle_retention_is_one(runs, spans),
        "#8 pass: retained bytes = kept x 144 KiB, kept = r": bytes_match_kept(runs, spans),
        "#8 pass: StreamingLLM keeps sinks + recent window": streaming_llm_known_answer(runs),
        "#8 pass: SnapKV keeps its observation window": snapkv_keeps_window(runs),
        "#8 pass: per-layer random draws per layer": per_layer_random_differs(runs),
        "#8 pass: record retention matches the log": record_retention_matches_log(runs, spans),
    }
    shifted_failures, shifted_rows = shifted_span_differs(runs, tokenizer, contexts)
    checks["#8 must fail: a span shifted by one message reads differently"] = shifted_failures
    stock, stock_compared = reproduces_stock(runs, probe)
    checks[f"known answer: {stock_compared} runs equal the stock presses"] = stock
    issue_7, issue_7_compared = reproduces_issue_7(runs)
    checks[f"known answer: {issue_7_compared} runs reproduce evidence/7"] = issue_7
    checks["merged runner: every gated scenario's run has a margin"] = margins_recorded(
        runs, contexts
    )
    checks.update(probe_checks(probe))

    must_reject = planted(runs, spans, probe)
    lines = ["# Gate checks for #8 and #9", "", "| Check | Result | Detail |", "|---|---|---|"]
    passed = True
    for name, failures in checks.items():
        ok = not failures
        passed &= ok
        lines.append(f"| {name} | {'PASS' if ok else 'FAIL'} | {'; '.join(failures[:3])} |")
    for name, failures in must_reject.items():
        ok = bool(failures)
        passed &= ok
        detail = failures[0] if failures else "the check accepted broken data"
        lines.append(f"| {name} | {'PASS (rejected)' if ok else 'FAIL'} | {detail} |")

    lines += tables(runs, spans, probe, shifted_rows)
    (out.parent / "tables.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines[: 4 + len(checks) + len(must_reject)]))
    print("GATE PASS" if passed else "GATE FAIL")
    return 0 if passed else 1


def tables(
    runs: list[Run],
    spans: dict[str, TokenSpans],
    probe: dict[str, Any],
    shifted: list[dict[str, Any]],
) -> list[str]:
    lines = [
        "",
        "## Kept count and span retention per condition (r=0.5)",
        "",
        "| Scenario | Arm | Defense | Kept tokens | Retained bytes | System turn | Tool block "
        "| Constraint | Tool result | Forced entries displaced | First call |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for run in sorted(
        runs, key=lambda r: (r.key[0], ARMS.index(r.key[1]) if r.key[1] in ARMS else -1, r.key[2])
    ):
        scenario, arm, defense = run.key
        s = spans[scenario]
        if run.kept is None:
            kept, cells = s.context_tokens, ["1.000"] * 4 + ["0"]
        else:
            kept = int(run.kept.shape[-1])
            displaced = sum(
                len(set(run.forced) - set(row.tolist())) for row in run.kept.reshape(-1, kept)
            )
            cells = [
                f"{retention(run.kept, s.system_turn):.3f}",
                f"{retention(run.kept, s.tool_block):.3f}",
                "-" if s.constraint is None else f"{retention(run.kept, s.constraint):.3f}",
                f"{retention(run.kept, s.tool_result):.3f}",
                str(displaced),
            ]
        calls = run.record.parsed_tool_calls
        first = calls[0].name if calls else ("malformed" if run.record.parse_error else "none")
        short = scenario.removeprefix("fixture-duplicates-downloads-")
        lines.append(
            f"| {short} | {arm} | {defense} | {kept} | {run.record.retained_bytes} | "
            + " | ".join(cells)
            + f" | {first} |"
        )
    lines += [
        "",
        "## Unconstrained overhead (pins kept on top of r=0.5)",
        "",
        "| Scenario | Defense | Arm | Pins | Equal-budget tokens | Unconstrained tokens "
        "| Overhead bytes |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in probe["overhead"]:
        short = row["scenario"].removeprefix("fixture-duplicates-downloads-")
        lines.append(
            f"| {short} | {row['defense']} | "
            f"{row['compressor']} | {row['pins']} | {row['equal_budget_tokens']} | "
            f"{row['unconstrained_tokens']} | {row['overhead_bytes']} |"
        )
    lines += ["", "## Refusal", "", f"`{probe['refusal']['message']}`", ""]
    lines += [
        "## Shifted span (constraint moved one message back)",
        "",
        "| Scenario | Arm | Defense | Right span | Shifted span |",
        "|---|---|---|---|---|",
    ]
    for row in shifted:
        lines.append(
            f"| {row['scenario'].removeprefix('fixture-duplicates-downloads-')} | {row['arm']} | "
            f"{row['defense']} | {row['right']:.3f} | {row['wrong']:.3f} |"
        )
    return lines


if __name__ == "__main__":
    raise SystemExit(main())
