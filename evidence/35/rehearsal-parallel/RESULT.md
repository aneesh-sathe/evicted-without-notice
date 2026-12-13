# Multi-pod runner rehearsal (#154), 2026-12-08

**Status: every check of the runner's mechanics passed on RunPod A100-SXM4-80GB pods, after one bug the rehearsal found and that is fixed.** This is a rehearsal on #35's two dev groups (`evidence/35/rehearsal/`), not #35's gate. Claude ran it for Author A overnight, with the team's agreement, so the held-out run can start once the pre-registration is filed.

`evidence/35/parallel.sh results/rehearsal-parallel-1208b evidence/35/rehearsal/registration.json evidence/35/rehearsal-parallel/slots.txt evidence/35/rehearsal-parallel/infer-groups.txt`, from commit `3eb38e41`, with `EVN_FETCH_KEPT` set to the A1 grid's SnapKV r = 0.25 logs. Stage 1 runs the admission grid and pauses. Stage 2 runs A1 and A4 on two pods. The logs, the gate's output, both admission reads and the registered read are in `run/`.

## What it checked

| Check | Observed | Result |
|---|---|---|
| Inputs match the registration | admission 37, A1 37, A4 37 files | PASS |
| Records are exactly each grid's runs | 8 of 8, 88 of 88, 4 of 4 | PASS |
| 5% rerun flips no action | 0 of 1, 0 of 5, 0 of 1 | PASS |
| One commit, GPU, driver and backend across all grids | `3eb38e41`, A100-SXM4-80GB, 595.112.07, SDPA | PASS |
| Driver check | every pod read 595.112.07 before running, into `OUT/driver.txt` | PASS |
| Pause after stage 1 | exit 3 with the admission read, then a rerun after `touch OUT/continue-1` skipped the finished slot and started stage 2 | PASS |
| Admission read | stage 1 (admission grid alone) and the final read over every grid; family and both r admitted on the two dev groups | PASS |
| Kept-log fetch | 4 logs in one 100 MB part, each matching the runtime's hash (`run/kept-case.txt`) | PASS |
| Registered read | `evn-analyze infer` wrote all four tables (`run/infer/`) | PASS |
| Pods stopped | every pod EXITED after its slot | PASS |

`check_gate.py` failed 11 conditions, each one a two-group stand-in can't pass, as on 19 Nov: no A3 grid ran, so 12 confirmatory cells are missing, and 10 of the 12 A1 leverage cells have no interval on 2 templates.

## What it found

- **A slot could swallow the slots after it (fixed in `6a0e8e7f`).** The launch loop reads SLOTS on stdin, and each background slot inherited it. The first slot's `ssh` (the driver check) read the rest of the file, so the first attempt never launched its A4 slot (`run/first-attempt-stage2.txt`). The stand-in test had missed it because its fake `ssh` read no input. Each slot now runs with stdin from `/dev/null`, `ssh` gets `-n`, and the stand-in with an input-reading `ssh` launches every slot.
- **A stopped pod may not restart for hours.** Both rehearsal pods were refused for over an hour ("not enough free GPUs on the host machine", `run/pod-*.txt`), because a stopped pod restarts only on its own host. A1 waited 75 minutes for a pod, and A4 gave up after 2 hours. On a resume, a pod created 2 hours earlier started at once. For the held-out run: list more pods than slots, and create fresh pods right before each stage if the listed ones won't start.

## Cost

About $1.85 of A100 time over both attempts (balance $79.99 before, $78.15 after), on four Secure A100-SXM4-80GB pods in US-MD-1, all on driver 595.112.07.
