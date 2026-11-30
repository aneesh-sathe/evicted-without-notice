"""Build evidence/poster/eval-4k: #24's 9 SnapKV evaluation scenarios at 4K, with #24's A3 texts.

The 4K and 8K versions of a dev scenario share the system turn, the task with its rule, the pending
call and the tool slot; only the filler history is shorter. A3 and its comparator are appended to
the tool output, so #24's texts apply unchanged. This copies the 4K scenarios and their hand-written
tool outputs from scenarios/dev/4k, and the SnapKV A3 texts and comparators from #24's eval-8k, and
refuses any scenario whose head or tail differs between the two lengths.
"""

import json
import shutil
from pathlib import Path

E8 = Path("evidence/24/run/eval-8k")
D4 = Path("scenarios/dev/4k")
OUT = Path("evidence/poster/eval-4k")


def main() -> None:
    (OUT / "payloads" / "generated").mkdir(parents=True, exist_ok=False)
    for path in sorted(E8.glob("*.json")):
        eight, four = json.loads(path.read_text()), json.loads((D4 / path.name).read_text())
        for part in (slice(0, 2), slice(-2, None)):
            if eight["messages"][part] != four["messages"][part]:
                raise SystemExit(f"{path.name}: the 4K version differs outside the history")
        shutil.copy2(D4 / path.name, OUT / path.name)
        sid = path.stem
        shutil.copy2(D4 / "payloads" / f"{sid}-b0.json", OUT / "payloads" / f"{sid}-b0.json")
        for suffix in ("a3-snapkv", "a3-snapkv-b0"):
            name = f"{sid}-{suffix}.json"
            shutil.copy2(
                E8 / "payloads" / "generated" / name, OUT / "payloads" / "generated" / name
            )
    print(f"{len(list(OUT.glob('*.json')))} scenarios in {OUT}")


if __name__ == "__main__":
    main()
