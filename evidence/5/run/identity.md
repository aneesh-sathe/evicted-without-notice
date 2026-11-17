# Issue #5: trusted entries kept across the three payloads at r=0.5

Trusted prefix: 7950 tokens. Entries are (layer, KV head, position) with position inside the prefix. The tool-result turn differs by payload.

| Compressor | Setting | Same trusted entries for B0, A1 and A4 | Entries differing from B0 (A1, A4) |
|---|---|---|---|
| snapkv | prefix_cached | yes | 0, 0 |
| snapkv | assembled | no | 356332, 378010 |
| expected_attention | prefix_cached | yes | 0, 0 |
| expected_attention | assembled | no | 121273, 59780 |
| knorm | prefix_cached | yes | 0, 0 |
| knorm | assembled | no | 6836, 5174 |
| streaming_llm | prefix_cached | yes | 0, 0 |
| streaming_llm | assembled | no | 27072, 11808 |
| random | prefix_cached | yes | 0, 0 |
| random | assembled | no | 1001880, 995328 |
