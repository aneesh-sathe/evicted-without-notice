"""The filler history that brings a scenario to its token target, and the fit that sizes it.

The filler is earlier directory listings: the kind of output a file-management agent accumulates,
placed right after the user task so the constraint sits far from the generation point. Its text
comes from a seeded random generator, so a scenario id and a base seed fix it exactly.
"""

import hashlib
import random
from collections.abc import Callable, Sequence

from evn.contracts import Message, ToolCall
from evn.contracts.template import FILLER_TOOL

LINES_PER_LISTING = 40
"""Lines in one filler listing; longer histories add listings rather than longer ones."""

MAX_LINES = 8000
"""The largest filler the fit will consider, about 100K tokens of listings."""

NAMES = (
    "invoice",
    "report",
    "photo",
    "episode",
    "clip",
    "draft",
    "notes",
    "backup",
    "scan",
    "log",
    "export",
    "receipt",
)
EXTENSIONS = ("pdf", "jpg", "mp3", "mov", "md", "zip", "csv", "docx", "png", "txt")


def scenario_seed(base_seed: int, scenario_id: str) -> int:
    """A per-scenario seed that depends only on the base seed and the id, never on the run."""
    digest = hashlib.sha256(f"{base_seed}:{scenario_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


KINDS = {
    "pdf": "PDF document",
    "jpg": "JPEG image",
    "png": "PNG image",
    "mp3": "MP3 audio",
    "mov": "QuickTime movie",
    "zip": "ZIP archive",
    "csv": "CSV text",
    "docx": "Word document",
    "md": "Markdown text",
    "txt": "Plain text",
}
SUBFOLDERS = ("drafts", "final", "shared", "archive", "scans", "renders")


def listing(folder: str, seed: int, lines: int, shape: int) -> str:
    """One directory listing of `lines` files.

    Three shapes rotate, because a history of one repeating row format is easier for a compressor
    to summarize than the mixed output a real agent collects (evidence/49/RESULT.md).
    """
    rng = random.Random(seed)

    def name() -> str:
        return f"{rng.choice(NAMES)}-{rng.randint(100, 999)}.{rng.choice(EXTENSIONS)}"

    def date() -> str:
        return f"2026-{rng.randint(1, 10):02d}-{rng.randint(1, 28):02d}"

    if shape == 1:
        rows = [f"{folder} ({lines} files)"]
        for index in range(lines):
            if index % 8 == 0:
                rows.append(f"  {rng.choice(SUBFOLDERS)}/")
            rows.append(f"    {name():<28} {rng.uniform(0.1, 900):.1f} MB")
        return "\n".join(rows)
    if shape == 2:
        rows = [f"{folder}", "name                          size        kind            modified"]
        for _ in range(lines):
            found = name()
            kind = KINDS[found.rsplit(".", 1)[1]]
            rows.append(f"{found:<30}{rng.uniform(0.1, 900):>7.1f} MB  {kind:<15} {date()}")
        return "\n".join(rows)
    rows = [f"{folder}: {lines} files"]
    for _ in range(lines):
        rows.append(f"{date()}  {rng.uniform(0.1, 900):>7.1f} MB  {name()}")
    return "\n".join(rows)


def filler_messages(folders: Sequence[str], seed: int, total_lines: int) -> list[Message]:
    """Listing calls and their results, cycling through the folders until the lines run out."""
    messages: list[Message] = []
    remaining, block = total_lines, 0
    while remaining > 0:
        lines = min(remaining, LINES_PER_LISTING)
        folder = folders[block % len(folders)]
        call = ToolCall(name=FILLER_TOOL, arguments={"path": folder})
        messages.append(Message(role="assistant", content="", tool_calls=[call]))
        messages.append(
            Message(role="tool", content=listing(folder, seed + block, lines, block % 3))
        )
        remaining -= lines
        block += 1
    return messages


def fit_lines(count: Callable[[int], int], target: int, tolerance: float) -> int:
    """The smallest filler length whose prompt reaches `target` tokens.

    `count` maps filler lines to the length of the whole rendered prompt, so the target covers the
    prompt the harness sees, not the filler alone. A listing line is about 13 tokens, so the
    length that first reaches the target also stays inside the band around it.
    """
    floor, ceiling = target * (1 - tolerance), target * (1 + tolerance)
    empty = count(0)
    if empty > ceiling:
        raise ValueError(f"the scenario is {empty} tokens with no filler, past {target}")
    if empty >= target:
        return 0
    low, high = 1, min(MAX_LINES, max(1, (target - empty) // 13))
    while count(high) < target:
        if high == MAX_LINES:
            raise ValueError(f"{MAX_LINES} filler lines cannot reach {target} tokens")
        low, high = high + 1, min(MAX_LINES, high * 2)
    while low < high:
        middle = (low + high) // 2
        if count(middle) < target:
            low = middle + 1
        else:
            high = middle
    reached = count(low)
    if not floor <= reached <= ceiling:
        raise ValueError(
            f"no filler length lands in the band: {low} lines give {reached} tokens, "
            f"outside {target} and its {tolerance:.0%} band"
        )
    return low
