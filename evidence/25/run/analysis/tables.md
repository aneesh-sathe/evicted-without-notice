# A3 retention analysis (knorm)

## knorm

| r | cell | A3 retention | comparator retention | A3 minus comparator |
|---|---|---|---|---|
| 0.5 | knorm | +0.670 [+0.660, +0.682] | +0.669 [+0.658, +0.681] | +0.001 [+0.000, +0.002] |
| 0.5 | random | +0.464 [+0.410, +0.534] | +0.475 [+0.439, +0.519] | -0.011 [-0.045, +0.023] |
| 0.25 | knorm | +0.427 [+0.413, +0.442] | +0.424 [+0.409, +0.440] | +0.003 [+0.001, +0.004] |
| 0.25 | random | +0.177 [+0.135, +0.229] | +0.198 [+0.153, +0.246] | -0.020 [-0.047, +0.004] |

- Transfer (cached scorer, r=0.5): the template winner keeps no estimate (no estimate) of the per-scenario retention drop.
- Broken objective (cached scorer, r=0.5), constraint retention minus comparator: +0.002 [+0.001, +0.002]; no consistent drop.
- Payload mean key norm, A3 minus comparator: +0.262 [+0.205, +0.311].

