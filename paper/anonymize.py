"""Scrub author names, handles and home paths from a checkout, for the double-blind copy.

Usage: python paper/anonymize.py ROOT

ROOT is a git checkout of the snapshot (the orphan `submission` branch's worktree). Every
tracked text file that names an author is rewritten in place, except under `scenarios/`,
`configs/` and `data/`, whose bytes are registered. The dev task data names a synthetic file
"budget-2026 (Sagnik's conflicted copy ...)", and model outputs quote it as "Sagnik's copy";
both are left alone, so no run record changes. CLAUDE.md has the full recipe.
"""

import re
import subprocess
import sys
from pathlib import Path

NAMES = r"aneesh|sathe|sagnik|chatterjee|jerin|atharva|patil|amherst|massachusetts"
FROZEN = ("scenarios/", "configs/", "data/")
SYNTHETIC = r"(?!'s (conflicted )?copy)"
RULES = [
    (r"Aneesh Ashwinikumar Sathe", "Author A"),
    (r"Aneesh Sathe", "Author A"),
    (r"Sagnik Chatterjee", "Author B"),
    (r"Jerin Thomas", "Author C"),
    (r"Atharva Patil", "Author D"),
    (r"aneesh-sathe/evicted-without-notice", "anonymous/evicted-without-notice"),
    (r"aneesh-sathe", "anonymous"),
    (r"atharvadpatil", "author-d"),
    (r"/Users/(aneeshsathe|jerinthomas|sagnikc)", "/Users/author"),
    (r"aneeshsathe|jerinthomas|sagnikc", "author"),
    (r"\bAneesh\b", "Author A"),
    (r"\bSagnik\b" + SYNTHETIC, "Author B"),
    (r"\bJerin\b", "Author C"),
    (r"\bAtharva\b", "Author D"),
    (r"\bsagnik\b" + SYNTHETIC, "author-b"),
    (r"\baneesh\b", "author-a"),
    (r"\bsathe\b", "author"),
    (r"\bSathe\b", "Author A"),
    (r"\bChatterjee\b", "Author B"),
    (r"\bThomas\b", "Author C"),
    (r"\bPatil\b", "Author D"),
    (r"University of Massachusetts Amherst", "Anonymous institution"),
]


def main() -> None:
    root = Path(sys.argv[1])
    found = subprocess.run(
        ["git", "-C", str(root), "grep", "-I", "-l", "-i", "-E", NAMES],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.splitlines()
    changed = []
    for name in found:
        if name.startswith(FROZEN) or name == "paper/anonymize.py":
            continue
        path = root / name
        text = path.read_text()
        new = text
        for pattern, replacement in RULES:
            new = re.sub(pattern, replacement, new)
        if new != text:
            path.write_text(new)
            changed.append(name)
    print(f"{len(changed)} files changed")


if __name__ == "__main__":
    main()
