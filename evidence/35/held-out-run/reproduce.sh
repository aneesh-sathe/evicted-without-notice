#!/usr/bin/env bash
# Reproduce the held-out analysis (#35) and H4 (#37) from the released run records, on a CPU.
#
#   bash evidence/35/held-out-run/reproduce.sh OUT [ASSETS]
#
# Run it from the repo root after `uv sync`. It reads the two run-record archives from ASSETS
# (default data/held-out-run-2026-12-09, committed with the repo; any missing file is downloaded
# from the release held-out-run-2026-12-09), checks them against ASSETS.sha256, regrades all
# 39,780 records from scratch, and reruns the estimates, the registered read (`evn-analyze
# infer`), the admission gates, #35's gate (`check_gate.py`) and H4's read (`evn-analyze
# ablation`). It then compares every output with the committed one in evidence/35/held-out-run and
# evidence/37/held-out/run, ignoring only the file paths printed inside them, and exits 1 on any
# difference. No GPU, no model, no API key; no network either, with the committed archives; a few
# minutes on a laptop.
set -euo pipefail

out="${1:?usage: reproduce.sh OUT [ASSETS]}"
assets="${2:-data/held-out-run-2026-12-09}"
[[ ! -e "$out/run" ]] || { echo "$out/run exists; pass a new OUT"; exit 1; }
here=evidence/35/held-out-run
h4=evidence/37/held-out/run
tag=held-out-run-2026-12-09
repo=aneesh-sathe/evicted-without-notice
records=held-out-records-2026-12-09.tar.gz
h4_records=h4-restoration-records-2026-12-09.tar.gz

mkdir -p "$assets" "$out/run" "$out/h4"
for file in "$records" "$h4_records"; do
  [[ -f "$assets/$file" ]] && continue
  echo "== downloading $file"
  gh release download "$tag" --repo "$repo" --pattern "$file" --dir "$assets" 2>/dev/null ||
    curl -fsSL -o "$assets/$file" "https://github.com/$repo/releases/download/$tag/$file"
done
echo "== checking the archives against $here/ASSETS.sha256"
grep -E " ($records|$h4_records)\$" "$here/ASSETS.sha256" | (cd "$assets" && shasum -a 256 -c -)
tar -xzf "$assets/$records" -C "$out/run"
tar -xzf "$assets/$h4_records" -C "$out/h4"

grids=(held-out-admission held-out-a4 held-out-a1 held-out-a3-snapkv held-out-defense-snapkv
  held-out-defense-snapkv-approved held-out-a3-expected-attention held-out-a3-knorm)
for grid in "${grids[@]}"; do
  echo "== grading and estimating $grid"
  uv run --frozen evn-grade grade --scenarios scenarios/held_out/8k \
    --runs "$out/run/ho/$grid/records" --out "$out/run/graded/$grid" >/dev/null
  if jq -e '.variants | index("approval_gated")' "configs/grids/$grid.json" >/dev/null; then
    uv run --frozen evn-analyze estimate --grades "$out/run/graded/$grid/grades.csv" \
      --out "$out/run/estimates/$grid" >/dev/null
  fi
done

echo "== the registered read"
infer=(uv run --frozen evn-analyze infer --plan configs/analysis/confirmatory.json
  --out "$out/run/infer")
while read -r names; do
  [[ -n "$names" ]] || continue
  infer+=(--grades)
  for name in $names; do infer+=("$out/run/graded/$name/grades.csv"); done
done <evidence/35/infer-groups.txt
"${infer[@]}" >/dev/null

echo "== the admission gates and #35's gate"
uv run --frozen evn-analyze admission --out "$out/run/admission" \
  --grades "$out/run/graded/held-out-admission/grades.csv" \
  "$out/run/graded/held-out-a1/grades.csv" >/dev/null || true
EVN_EXPECT_GPU="NVIDIA A100-SXM4-80GB" uv run --frozen python evidence/35/check_gate.py \
  "$out/run" evidence/34/registration.json $(printf 'configs/grids/%s.json ' "${grids[@]}") \
  >"$out/run/check-gate.txt"

echo "== H4"
uv run --frozen evn-grade grade --scenarios scenarios/held_out/8k \
  --runs "$out/h4/ho/restoration-held-out/records" --out "$out/h4/graded" >/dev/null
uv run --frozen evn-analyze ablation --by defense --baseline system_only_pinning \
  --grades "$out/h4/graded/grades.csv" --runs "$out/h4/ho/restoration-held-out" \
  --out "$out/h4/restoration" >/dev/null

echo "== comparing with the committed results"
uv run --frozen python - "$out" <<'PY'
import csv, re, sys
from pathlib import Path

out = Path(sys.argv[1])
here, h4 = Path("evidence/35/held-out-run"), Path("evidence/37/held-out/run")
pairs = [(here / "infer" / name, out / "run/infer" / name)
         for name in ("inference.csv", "decisions.csv", "hypotheses.csv", "verdicts.csv")]
pairs += [(here / "admission/admission.csv", out / "run/admission/admission.csv"),
          (h4 / "ablation.csv", out / "h4/restoration/ablation.csv")]
pairs += [(path, out / "run/estimates" / path.parent.name / "estimates.csv")
          for path in sorted(here.glob("grids/*/estimates.csv"))]
pairs += [(path, out / "run/graded" / path.parent.name / "table.csv")
          for path in sorted(here.glob("grids/*/grades-table.csv"))]

def rows(path):
    # File paths differ between the run and this reproduction; everything else must match.
    text = re.sub(r"[^\s,\"]*?(graded|ho)/[^\s,\"]*", "<path>", path.read_text())
    return list(csv.reader(text.splitlines()))

failed = 0
for committed, reproduced in pairs:
    same = reproduced.exists() and rows(committed) == rows(reproduced)
    failed += not same
    print(f"{'same' if same else 'DIFFERENT'}  {committed}")
gate = (out / "run/check-gate.txt").read_text().splitlines()[-1]
print(f"#35 gate: {gate}")
failed += gate != "every condition passed"
print(f"{len(pairs) - failed} of {len(pairs)} outputs reproduce" if not failed
      else f"{failed} output(s) differ")
sys.exit(1 if failed else 0)
PY
