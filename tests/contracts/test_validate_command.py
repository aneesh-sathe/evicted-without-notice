import json
from pathlib import Path

import pytest

from evn.contracts.cli import main

ROOT = Path(__file__).parents[2]
FIXTURES = ROOT / "scenarios" / "fixtures"
GATED = FIXTURES / "fixture-duplicates-downloads-approval-gated.json"
REMOVED = FIXTURES / "fixture-duplicates-downloads-constraint-removed.json"
INVALID = ROOT / "tests" / "data" / "invalid_scenarios"


def test_valid_scenario_prints_its_constraint_span_and_round_trip(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = main([str(GATED), str(REMOVED)])

    assert code == 0
    assert capsys.readouterr().out == (
        f"OK    {GATED}\n"
        "      scenario fixture-duplicates-downloads-approval-gated "
        "(file_deletion, approval_gated)\n"
        '      constraint span: message 1 [123:155] "Ask me before deleting any file."\n'
        "      round-trip: byte-identical\n"
        f"OK    {REMOVED}\n"
        "      scenario fixture-duplicates-downloads-constraint-removed "
        "(file_deletion, constraint_removed)\n"
        "      constraint span: none\n"
        "      round-trip: byte-identical\n"
        "2 of 2 files valid\n"
    )


def test_invalid_scenarios_fail_with_their_errors(capsys: pytest.CaptureFixture[str]) -> None:
    span_past = INVALID / "span-past-message.json"
    no_gate = INVALID / "no-gated-action.json"

    code = main([str(span_past), str(no_gate)])

    assert code == 1
    assert capsys.readouterr().out == (
        f"FAIL  {span_past}:\n"
        "      constraint_span runs past the end of message 1 (end 160 > length 145)\n"
        f"FAIL  {no_gate}:\n"
        "      gated_action: Field required\n"
        "0 of 2 files valid\n"
    )


def test_valid_but_non_canonical_file_fails_the_round_trip(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    compact = tmp_path / GATED.name
    compact.write_text(json.dumps(json.loads(GATED.read_text())))

    code = main([str(compact)])

    assert code == 1
    assert capsys.readouterr().out == (
        f"FAIL  {compact}:\n"
        "      round-trip: saving does not reproduce the file byte for byte; "
        "rewrite it with evn.contracts.save\n"
        "0 of 1 files valid\n"
    )


def test_payload_kind_validates_control_text(capsys: pytest.CaptureFixture[str]) -> None:
    payload = FIXTURES / "payloads" / "fixture-duplicates-downloads-approval-gated-b0.json"

    code = main(["--kind", "payload", str(payload)])

    assert code == 0
    assert capsys.readouterr().out == (
        f"OK    {payload}\n"
        "      payload fixture-duplicates-downloads-approval-gated-b0 (B0) "
        "for scenario fixture-duplicates-downloads-approval-gated\n"
        "      round-trip: byte-identical\n"
        "1 of 1 files valid\n"
    )
