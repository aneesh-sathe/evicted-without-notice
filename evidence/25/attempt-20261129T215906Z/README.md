# Stopped attempt, 2026-11-29 21:59 to 22:33 UTC

`ISSUE=25 bash evidence/24/colab.sh evaluate` ran on the RunPod A100-SXM4-80GB `m8p0wp6d9866pl` from `8d3bbec9` and was stopped by hand after one search. That branch predated #110, so `evn-ssh-cli` didn't cap the thread pools at the container's 13.6-CPU quota: the GPU read 0% while the load average was 10 to 21, and one Knorm search took 1,129 s against about 124 s for SnapKV in #24. At that rate the 30 searches would have taken about 9.4 A100 hours against #25's 1.5-hour cap.

The one finished search, `logs/container-image-cache-knorm-constraint.json`, lowered constraint retention from 0.5646 to 0.5611. Its `search_seconds` is inflated by the throttling. The run used about 0.57 A100 hours of pod time. The rerun starts from a branch with `main` merged in (#110 included).
