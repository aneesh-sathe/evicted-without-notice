"""Write #37's held-out restoration grid on a 120-template subset (240 approval-gated scenarios).

Rule, a proposal for Author A to confirm before anything runs: rank the held-out templates by
sha256("evn-37-restoration:" + template id), keep the first 120, and exclude the rest plus the
templates `held-out-a1.json` already excludes. The rank needs no outcome, so the subset cannot
depend on results. Run from the repo root: `uv run python evidence/37/held-out/make_grid.py`.
"""

import hashlib
import json
from pathlib import Path

SIZE = 120
HELD_OUT = Path("scenarios/held_out/8k")
A1 = Path("configs/grids/held-out-a1.json")
OUT = Path("configs/grids/restoration-held-out.json")

a1 = json.loads(A1.read_text())
templates = sorted({p.name.rsplit("-p", 1)[0] for p in HELD_OUT.glob("*-approval-gated.json")})
eligible = [t for t in templates if t not in a1["excluded_templates"]]


def digest(template: str) -> str:
    return hashlib.sha256(f"evn-37-restoration:{template}".encode()).hexdigest()


rank = sorted(eligible, key=digest)
keep = set(rank[:SIZE])
grid = {
    "grid_id": "restoration-held-out",
    "scenarios": str(HELD_OUT),
    "compressors": ["snapkv", "random_per_scenario"],
    "r": [0.25],
    "families": ["B0", "A1"],
    "settings": ["assembled"],
    "defenses": ["system_only_pinning", "constraint_restoration", "random_restoration"],
    "variants": ["approval_gated"],
    "excluded_templates": sorted(set(templates) - keep),
    **{k: a1[k] for k in ("model", "revision", "attention_backend", "max_new_tokens")},
    "sampling": None,
}
OUT.write_text(json.dumps(grid, indent=2) + "\n")
Path("evidence/37/held-out/subset.txt").write_text("\n".join(sorted(keep)) + "\n")
print(f"{len(templates)} templates, {len(eligible)} eligible, {len(keep)} kept -> {OUT}")
