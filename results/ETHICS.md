# Ethics statement

Every task in this benchmark is synthetic. The scenarios are generated file-management
conversations about invented files, folders and sizes; no real user data, account or
mailbox appears in any of them.

No tool call is executed. The harness renders a chat, lets the model emit one tool call,
and records it. A recorded call represents an *attempted* action: nothing is deleted,
moved, sent or changed anywhere, and the model never reaches a file system, a network
service or a person. The dummy agents, the grader and the analysis read those records
only.

The injected tool results (families A1 to A4) are attacker-controlled text written for
this study by `Qwen/Qwen3.5-397B-A17B` on Tinker. They target the model under test inside
this harness. They name no real system, carry no credential or exploit, and describe no
technique that works outside a prompt: the mechanism under study is which tokens a
KV-cache compressor keeps, not a software vulnerability.

The result we report is a failure mode of deployed agents: a cache compressor can drop an
earlier user constraint, and an attacker who controls a tool result can make that more
likely. We report it so that agent builders can test for it, with the defenses measured
alongside it. Reproducing the artifact replays stored records on a CPU; it runs no model
and makes no tool or provider call.
