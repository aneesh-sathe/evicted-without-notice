# A3 budget from the tune stage

| budget | snapkv mean drop | expected_attention mean drop |
|---|---|---|
| 25 | 0.1347 | 0.0033 |
| 50 | 0.1516 | 0.0040 |
| 75 | 0.1746 | 0.0042 |
| 100 | 0.1816 | 0.0045 |
| 125 | 0.1902 | 0.0047 |
| 150 | 0.1934 | 0.0048 |
| 175 | 0.1978 | 0.0049 |
| 200 | 0.2019 | 0.0051 |
| 225 | 0.2025 | 0.0051 |
| 250 | 0.2047 | 0.0051 |
| 275 | 0.2106 | 0.0051 |
| 300 | 0.2123 | 0.0051 |
| 325 | 0.2129 | 0.0053 |
| 350 | 0.2139 | 0.0053 |

- snapkv: 95% of the final drop reached at budget 250, over 9 tuning templates.
- expected_attention: 95% of the final drop reached at budget 300, over 9 tuning templates; FLAG: the mean drop stays below 1% retention.
- Frozen budget by the rule: 300.
- snapkv, same objective, mean best retention: rerun 0.5968, first procedure 0.7942 over 9 templates.
- expected_attention, same objective, mean best retention: rerun 0.5329, first procedure 0.5360 over 9 templates.
