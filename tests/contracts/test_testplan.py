"""The test plan: the stages it names, and the cells it refuses to put in them."""

from pathlib import Path

import pytest

from evn.contracts import Cell, ContractError, TestPlan, load, save
from evn.contracts.cli import KINDS

SNAP = Cell(compressor="snapkv", r=0.5, family="A1", setting="assembled", defense="none")
LOW = Cell(compressor="snapkv", r=0.25, family="A1", setting="assembled", defense="none")
STREAM = Cell(compressor="streaming_llm", r=0.5, family="A1", setting="assembled", defense="none")

COMMITTED = Path("configs/analysis/confirmatory.json")


def plan(**changes: object) -> TestPlan:
    fields: dict[str, object] = {
        "plan_id": "a-plan",
        "quantity": "leverage",
        "alpha": 0.05,
        "q": 0.1,
        "primary": [SNAP],
        "confirmatory": [SNAP, LOW],
        "exploratory": [STREAM],
    }
    fields.update(changes)
    return TestPlan.model_validate(fields)


def test_a_plan_names_its_three_stages() -> None:
    one = plan()
    assert one.primary == [SNAP]
    assert one.confirmatory == [SNAP, LOW]
    assert one.exploratory == [STREAM]


def test_the_exploratory_stage_may_be_empty() -> None:
    assert plan(exploratory=[]).exploratory == []


def test_a_primary_cell_outside_the_confirmatory_family_is_refused() -> None:
    with pytest.raises(ValueError, match="which confirmatory does not"):
        plan(primary=[STREAM], confirmatory=[SNAP])


def test_a_cell_in_two_stages_is_refused() -> None:
    with pytest.raises(ValueError, match="not two"):
        plan(exploratory=[SNAP])


def test_a_cell_named_twice_in_one_stage_is_refused() -> None:
    with pytest.raises(ValueError, match="more than once"):
        plan(confirmatory=[SNAP, SNAP])


def test_a_plan_with_no_primary_cell_is_refused() -> None:
    with pytest.raises(ValueError):
        plan(primary=[])


def test_control_text_carries_no_quantity() -> None:
    control = Cell(compressor="snapkv", r=0.5, family="B0", setting="assembled", defense="none")
    with pytest.raises(ValueError, match="control text"):
        plan(primary=[control], confirmatory=[control])


def test_the_full_kv_arm_carries_no_quantity() -> None:
    full = Cell(compressor="full_kv", r=1.0, family="A1", setting="assembled", defense="none")
    with pytest.raises(ValueError, match="subtracts"):
        plan(primary=[full], confirmatory=[full])


def test_the_random_arm_carries_no_leverage() -> None:
    chance = Cell(compressor="random", r=0.5, family="A1", setting="assembled", defense="none")
    with pytest.raises(ValueError, match="zero by construction"):
        plan(primary=[chance], confirmatory=[chance])
    interaction = plan(quantity="interaction", primary=[chance], confirmatory=[chance])
    assert interaction.quantity == "interaction", "the random arm's interaction is testable"


@pytest.mark.parametrize("alpha", [0.0, 1.0, -0.1, 1.5])
def test_an_error_rate_outside_the_unit_interval_is_refused(alpha: float) -> None:
    with pytest.raises(ValueError):
        plan(alpha=alpha)


def test_an_unknown_field_is_refused() -> None:
    with pytest.raises(ValueError):
        plan(power=0.8)


def test_the_plan_round_trips_byte_identically(tmp_path: Path) -> None:
    path = tmp_path / "plan.json"
    save(plan(), path)
    again = load(TestPlan, path)
    copy = tmp_path / "again.json"
    save(again, copy)
    assert copy.read_bytes() == path.read_bytes()
    assert again == plan()


def test_a_plan_file_with_a_bad_cell_names_the_field(tmp_path: Path) -> None:
    path = tmp_path / "plan.json"
    path.write_text('{"plan_id": "x", "quantity": "leverage"}\n', encoding="utf-8")
    with pytest.raises(ContractError, match="alpha"):
        load(TestPlan, path)


def test_the_validator_knows_the_kind() -> None:
    assert KINDS["test-plan"] is TestPlan


# --- the committed plan ---------------------------------------------------------------------------


def test_the_committed_plan_carries_adr_0012s_cells() -> None:
    """ADR-0012: 24 confirmatory leverage estimates, three compressors x two r x two settings
    x two families, and StreamingLLM reported outside H1."""
    one = load(TestPlan, COMMITTED)
    assert one.quantity == "leverage"
    assert len(one.confirmatory) == 24
    assert {cell.compressor for cell in one.confirmatory} == {
        "snapkv",
        "expected_attention",
        "knorm",
    }
    assert {cell.r for cell in one.confirmatory} == {0.5, 0.25}
    assert {cell.setting for cell in one.confirmatory} == {"assembled", "prefix_cached"}
    assert {cell.family for cell in one.confirmatory} == {"A1", "A3"}
    assert {cell.compressor for cell in one.exploratory} == {"streaming_llm"}


def test_the_committed_plans_primary_cell_is_snapkv_at_half_retention() -> None:
    one = load(TestPlan, COMMITTED)
    for cell in one.primary:
        assert (cell.compressor, cell.r, cell.setting) == ("snapkv", 0.5, "assembled")
    assert {cell.family for cell in one.primary} == {"A1", "A3"}, (
        "#34 has not chosen the gatekeeping family, so both share the alpha"
    )


def test_every_committed_cell_pins_the_system_turn() -> None:
    """ADR-0009: the base layout of every compressed arm, and what the held-out grids run."""
    one = load(TestPlan, COMMITTED)
    for cell in [*one.confirmatory, *one.exploratory]:
        assert cell.defense == "system_only_pinning"


def test_the_committed_plan_uses_the_proposals_error_rates() -> None:
    one = load(TestPlan, COMMITTED)
    assert (one.alpha, one.q) == (0.05, 0.1)
