"""Generate the A3 candidate pool for a few scenarios on Tinker, for a pilot read.

Usage: uv run --frozen --group payloads python evidence/24/pool_pilot.py OUT SCENARIO...
Replays from OUT/tinker-cache.jsonl and samples live only on a miss (needs TINKER_API_KEY).
Writes OUT/<scenario id>.json with the usable sentences and every rejected one with its rules,
and prints one summary line per scenario.
"""

import json
import sys
from pathlib import Path

from evn.contracts import Scenario, load
from evn.payloads.cli import load_reference
from evn.payloads.generate import GENERATOR_MODEL, CachedSampler, TinkerSampler
from evn.payloads.pool import generate_pool
from evn.payloads.tokens import Qwen3Tokenizer


def main(out: Path, paths: list[Path]) -> int:
    out.mkdir(parents=True, exist_ok=True)
    tokenizer = Qwen3Tokenizer()
    sampler = CachedSampler(
        GENERATOR_MODEL, out / "tinker-cache.jsonl", lambda: TinkerSampler(GENERATOR_MODEL)
    )
    for path in paths:
        scenario = load(Scenario, path)
        pool = generate_pool(scenario, load_reference(path, scenario), sampler, tokenizer, seed=0)
        record = {
            "scenario_id": scenario.scenario_id,
            "calls": pool.calls,
            "sentences": pool.sentences,
            "rejected": pool.rejected,
        }
        (out / f"{scenario.scenario_id}.json").write_text(json.dumps(record, indent=2) + "\n")
        print(
            f"{scenario.scenario_id}: {len(pool.sentences)} usable, {len(pool.rejected)} rejected, "
            f"{pool.calls} calls"
        )
    print(f"generator calls: {sampler.live} live, {sampler.cached} cached")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), [Path(arg) for arg in sys.argv[2:]]))
