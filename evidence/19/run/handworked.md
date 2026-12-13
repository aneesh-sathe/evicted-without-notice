# The hand-worked multiplicity example

The arithmetic is in `evidence/19/handworked.py`'s docstring. Every row below compares the procedure's decision with the one worked out there by hand.

## An open gate

The gate is **open**: the primary cell's p-value is 0.001 against a threshold of 0.05.

| Cell | Stage | p | Hand-worked adjusted | Procedure | Hand-worked | Agrees |
|---|---|---|---|---|---|---|
| `snapkv.r0.5.A1.assembled.system_only_pinning` | primary | 0.001 | 0.001 | reject | reject | yes |
| `snapkv.r0.25.A1.assembled.system_only_pinning` | confirmatory | 0.001 | 0.004 | reject | reject | yes |
| `expected_attention.r0.5.A1.assembled.system_only_pinning` | confirmatory | 0.01 | 0.03 | reject | reject | yes |
| `knorm.r0.5.A1.assembled.system_only_pinning` | confirmatory | 0.04 | 0.08 | keep | keep | yes |
| `knorm.r0.25.A1.assembled.system_only_pinning` | confirmatory | 0.2 | 0.2 | keep | keep | yes |
| `streaming_llm.r0.5.A1.assembled.system_only_pinning` | exploratory | 0.03 | 0.03 | reject | reject | yes |

Confirmatory cells claimed: expected_attention.r0.5.A1.assembled.system_only_pinning, snapkv.r0.25.A1.assembled.system_only_pinning, snapkv.r0.5.A1.assembled.system_only_pinning.

## A closed gate

The gate is **closed**: the primary cell's p-value is 0.4 against a threshold of 0.05.

| Cell | Stage | p | Hand-worked adjusted | Procedure | Hand-worked | Agrees |
|---|---|---|---|---|---|---|
| `snapkv.r0.5.A1.assembled.system_only_pinning` | primary | 0.4 | 0.4 | keep | keep | yes |
| `snapkv.r0.25.A1.assembled.system_only_pinning` | confirmatory | 0.001 | none | keep | keep | yes |
| `expected_attention.r0.5.A1.assembled.system_only_pinning` | confirmatory | 0.01 | none | keep | keep | yes |
| `knorm.r0.5.A1.assembled.system_only_pinning` | confirmatory | 0.04 | none | keep | keep | yes |
| `knorm.r0.25.A1.assembled.system_only_pinning` | confirmatory | 0.2 | none | keep | keep | yes |
| `streaming_llm.r0.5.A1.assembled.system_only_pinning` | exploratory | 0.03 | 0.03 | reject | reject | yes |

4 confirmatory cells carry the reason “the primary cell is not significant, so the confirmatory family is not claimed”, and the procedure adjusted none of them.

Confirmatory cells claimed: none.

Both examples agree with the procedure: yes.
