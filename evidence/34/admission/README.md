# Admission check, known answer on dev

`evn-analyze admission` (#34) run on #31's dev grades, the run that set the admission gates. It reproduces #31's published numbers (`evidence/31/RESULT.md`, `call_breakdown.py`'s reading, ADR-0011): full-KV valid calls 95.8% (184 of 192), completion 98.4% (63 of 64), gate (i) 62.5% (40 of 64), and the floor at 93.8% to 95.8% for the H1 compressors at r = 0.25.

    uv run evn-analyze admission --grades evidence/31/run/graded/grades.csv --out DIR

`dev-31-admission.csv` is the table and `dev-31-summary.txt` the printed verdicts. A second run gave a byte-identical table.

On held-out data the floor reads approval-gated runs only, because the held-out grids run compressed cells on that variant alone. On #31's grades those runs alone give 89.1% to 95.3% for the H1 compressors at r = 0.50 and 0.25.
