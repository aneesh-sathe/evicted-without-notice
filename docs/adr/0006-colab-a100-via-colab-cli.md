# GPU work runs on Colab A100 runtimes through the Colab CLI

Every GPU run, from smoke tests to pilots and confirmatory cells, uses a Colab A100 runtime driven from a terminal. Google's official Colab CLI (`google-colab-cli`) does the driving, and `evn-colab` wraps it. The team has no RunPod access, and the COOK cluster cannot run the study. COOK's GTX 1080 Ti and TITAN X cards are Pascal parts with 11-12 GB each. They have no bf16 support and run fp16 at a small fraction of their fp32 speed. Qwen3-8B in bf16 is about 16 GB, so it fits on no single card, and splitting it across cards in another precision would change the numbers we report. COOK's K80s are too old for current PyTorch. The Colab CLI provisions a runtime, uploads files, runs commands and stops the runtime without a browser, so runs are scripted and repeatable.

## Considered options

- **RunPod.** This was the original plan, but we have no access.
- **COOK cluster.** Its GPUs can't hold or fairly run Qwen3-8B in bf16, as described above.
- **Colab notebooks in a browser.** The hardware is the same, but every run would need a person to click through it.

## Consequences

- Colab guarantees neither an A100 nor which A100 (40 GB or 80 GB). Every run records the GPU name and memory, and paired comparisons refuse mixed GPU types (#6). `evn-colab up` refuses and stops any runtime but an A100-SXM4-40GB, and manifests record the NVIDIA driver, which a resume must match (#50).
- Eager attention at 8K runs out of memory on a 40 GB A100 (measured 2026-11-05, `evidence/49/`), so confirmatory cells use SDPA, with one backend per paired cell. SDPA at 8K peaks at 17.1 GiB.
- Runs spend Colab compute units, at 6.73 units per hour on an A100 (measured 2026-11-04). The 698 units left buy about 104 A100-hours, which is below the proposal's estimate of 120-215 hours for the full matrix. The confirmatory grid needs more units or a smaller scope.
- A Colab runtime can be reclaimed, and Google publishes no maximum lifetime, so long grids run as resumable chunks (#6). `evn-colab run --sync` copies finished records to the Mac on a fixed interval, so a lost runtime costs one interval of runs, or one slow poll if longer, and `evn-colab push` resumes the grid on a new runtime (#50, `evidence/50/`).
- Four separate runtimes gave byte-identical generations over two days (`evidence/49/`), so moving a grid between runtimes hasn't changed results so far.
- `evn-colab up` uploads the committed tree, not the working copy, so every remote run maps to a commit.

## Amendment, 2026-11-28: a rented RunPod A100-SXM4-80GB

From 20:42 UTC on 2026-11-27 Colab answered nearly every A100 request with "Service Unavailable": one usable runtime, about 8 minutes, in 24 hours of hourly tries. About 85 A100 hours of work were waiting (the six queued gate and tune jobs, the rest of A3, and the held-out block for #35 and #36). Author A decided on 2026-11-28 to rent a GPU, and chose a RunPod A100-SXM4-80GB on Community Cloud ($1.39 an hour) after RunPod showed no A100-SXM4-40GB in stock.

- **Same chip, more memory.** The 80 GB card is the same GA100 die in the same SXM4 form factor as the dev runs' 40 GB card. Qwen3-8B at 8K peaks at 17.1 GiB, so the extra memory changes nothing the study measures. The driver and host differ from Colab's.
- **One GPU type per grid.** Grids already refuse to mix GPU types or drivers in one directory, and every manifest records the GPU. Dev evidence stays on Colab's 40 GB card. New runs on the pod are compared only with runs on the pod, except where a report says otherwise.
- **How.** `evn-ssh-cli` (#105) stands in for the Colab CLI over ssh, and `EVN_RUNPOD_POD` makes `up` start the pod and `down` stop it (#106). `EVN_EXPECT_GPU` tells `up` which GPU to accept, and the pin stays the 40 GB card.
- **Billing.** Every gate script's EXIT trap stops the pod, which ends GPU billing. A stopped pod pays only for its 50 GB volume.
