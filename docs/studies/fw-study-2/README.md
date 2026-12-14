# Study 2 | Can B19 return useful results sooner?

**Advance the progressive schedule to a controlled integration trial. Keep the current aerodynamic methods and aircraft decisions.** On the same eight logical CPUs, a B19 development request returned a provisional 12 m/s trim or CG observation in **39.25–41.60 seconds**. The existing public request exposed its first aerodynamic numbers with the final reply. All four experimental replies matched the original numerical evidence, including the same nine unresolved CG stations.

[Protocol and inherited decisions](PROTOCOL.md) · [Runtime and hardware](runtime/README.md) · [Tunnel model audit](TUNNEL.md) · [Profile drag](drag/README.md) · [Trim and CG](trim/README.md) · [flow5](flow/README.md) · [Fault replay](progressive/README.md) · [Regression controls](controls/README.md) · [Proposed workload limits](LIMITS.md)

## What the designer would see

Seconds from submitting the request to receiving the observation on the client. Each configuration used a fresh server and three subsequent warm requests, with fresh numerical state. Server startup adds 9.09 s for stock and 4.71 s for the experiment before submission. The first geometry message is excluded from aerodynamic timing.

| Observation | Stock cold | Progressive cold | Stock warm median [range] | Progressive warm median [range] |
|---|---:|---:|---:|---:|
| First aerodynamic value | 251.75 | 41.60 | 257.40 [243.85–315.25] | 40.53 [39.25–41.18] |
| W7 available to client | 251.75 | 132.26 | 257.40 [243.85–315.25] | 127.61 [127.56–135.16] |
| Final development reply | 251.75 | 206.40 | 257.40 [243.85–315.25] | 209.01 [204.35–209.22] |

The observed warm median fell by **48.39 s (18.8%)**. Both builds used the same uncut B19 export, custom CPU budget and stock AVL. This was a shared Windows desktop with WSL2, an Intel Core Ultra 9 285 and an RTX 5070. The runs used the CPU. Stock ran first, then progressive, with other study work active. The blocks were not interleaved. Five fresh AVL retries in the slow stock trial recovered all evidence after five minutes. Treat these timings as a result on this machine, with uncertain attribution to scheduling alone. They do not establish performance on the designer's laptop.

The experiment started fixed-speed cruise and CG work while W7 ran. It reused an identical power-off result when the CG request needed it. Once W7 arrived, the longest remaining dependency ran through launch trim and the signed roll check. All four runs met the first-value and low-speed goals and finished within five minutes. **Guarded stability and CG missed 90 s in every run.** The first values carry an explicit provisional label until the speed condition is checked. A separate memory-limited pilot showed why this matters. It returned observations, then withdrew their eligibility when the guard could not run. Its incomplete record is excluded from the table.

A [separate direct replay](runtime/development-direct.json) recomputed the common W7, forward cruise and nine-station CG work in 241.61 s. It completed 12 tasks with 11 AVL and five lifting-line calls. The full development screen also includes launch, roll and other diagnostic work. A single scoped replay cannot establish a speedup.

[Full numerical verification](controls/README.md) on two different controls took 320.70 and 1,207.96 s. The screens retained all 31 passing original stations and three additional stations that failed deeper checks. The four further ambiguous cases remained unresolved on the screen. B06 reproduced its 17 guarded blocks. No new full B19 verification is claimed.

## Does the wind-tunnel model match?

**The built MH45 was too thick to stand in for the nominal airfoil.** The [original report, printed p. 40](https://m-selig.ae.illinois.edu/uiuc_lsat/Low-Speed-Airfoil-Data-V1.pdf#page=65) explicitly warns about that difference. I checked the published specimen table, actual coordinates, test configuration, corrections and wake sampling against the frozen inputs. The team also recorded the parameters the solvers actually received. The [source audit](TUNNEL.md) distinguishes the physical model from the numerical fit. The measured midspan edge closes. The analytic fit leaves a 0.679 mm gap.

![At the same Reynolds number and measured lift, changing the XFOIL contour changes the signed drag error and loses one bracket](drag/mh45-cruise-errors.png)

With the same XFOIL solver, changing contour representation changed whether a drag prediction was supported at **12 of 40** observations. Only 24 had predictions on both contours. Three of those crossed the 15% error threshold, all outside the ten cruise points. Within the cruise subset, six points passed on both geometries, three missed on both and one lost the fitted bracket. Merely changing the frame of reference left those cruise classifications unchanged. At Re 302,600 and Cl 0.314 the error changed from +9.7% on the measured coordinates to −4.7% on the fit. The experiment cannot assign that change to a single feature of the contour.

The matched-fit all-XFOIL strategy met the cruise target at 6/10 points and the NeuralFoil/XFOIL hybrid at 5/10. Only five of nine Reynolds blocks reached the required paired coverage. On the frozen installed B19 state, the hybrid reduced median section preparation and evaluation from 118.82 to 23.06 s. The common-frame check still lacked support on a deflected strip for both strategies. Neither supplied a complete independent drag or power budget. The [power and endurance sensitivity](drag/README.md) holds unobserved contributions fixed. It cannot establish an endurance improvement. The MH45 measurements concern one clean section. They provide no direct B19 flight validation.

## Component decisions

| Component | Recommendation and evidence |
|---|---|
| Progressive scheduling | Continue in isolation. Repeat with alternating order on the target machine before production adoption. Keep explicit corrections, guard dependencies and client timestamps. The [13 fault scenarios](progressive/README.md) passed in a separate process harness. Stop-and-save remains experimental. |
| Headless flow5 v7.58 | Keep the worker as a reference adapter. All 32 same-library pairs agreed at native export precision, covering 160 states and 8,960 strip rows per route. B19 viscous peak memory fell from 576–603 to 95–118 MiB, while thick inviscid time rose 13.3% and thin viscous time rose 6.9%. Retain the script oracle, check actual output coverage and investigate overhead before switching. |
| Path-dependent results | Preserve direction, initialization and predecessor history in the scheduler key. The 4° VSM loads were 2.413 and 2.329 N. A geometry, polar or failure between requests must never contaminate the next state. |
| Sparse characterization | Use only to seed a directly checked trim. Lift met tolerance in five withheld cases, but each case missed at least one other coefficient. A repeated powered cruise took 15.63 s with a direct guard versus 30.75 s from a generic seed. Reusable characterization cost 185.05 s before that comparison. Keep it off the initial response path. |
| Coupled trim | Check actual force, pitch, thrust and polar coverage after each correction. Two direct climbs exhausted the original path-step allowance. Changing only the starting estimate in a separate replay recovered both. This is a consistency check within the numerical model. |
| CG search | Retain the grid. All 18 W2/W3 labels agreed. The 12 direct probes and fixed-state moment transfer do not certify an interval between samples. A tighter bound recovered narrow and disconnected synthetic regions, but its known slope limit has no demonstrated B19 counterpart. |
| GPU | Keep CPU as default. On the longer 15-polar replay the GPU was 13.2% faster on CPUs 8–15 and 12.2% slower on CPUs 0–7. Both runs showed overlap between device operations and section work. The effect did not repeat. No complete accelerated B19 request was measured. [Device and transfer evidence](runtime/README.md) includes failed pilots and same-size mesh checks. |

The historical W7 estimate remains 9.054 m/s against the 8 m/s target, with its 10.865 m/s launch basis and known extrapolation gap. W7 can miss that target while still admitting a 12 m/s diagnostic. No new minimum controllable speed, launch clearance, ranking, P1 or CG decision follows. The airframe retains the original uncut mass and aerodynamic geometry. W9 remains open for the final installation and 15 mm disc-clearance check.

## Review and replay

This experimental branch descends from [Study 1B at 017941d6](https://github.com/M0ooBot/Optimizer/tree/017941d6db8f1be0701a93a53c988eed50cbd285). Only the new study evidence and tools changed. Sol subagents implemented the experiments and independently reviewed other agents' code. [Numerical review](runtime/independent-review.md) · [Runtime review](progressive/runtime-review.md) · [Source and evidence inventory](evidence.sha256)

Run these read-only checks from the checkout root. The inventory covers the new package. The earlier verifiers retain their own frozen inventories. Use the component reports for solver builds, version pins, hardware and replay commands. Regenerate numerical outputs in fresh directories.

```sh
python -m tools.aero29.verify_evidence
python -m tools.fw_study_1.verify
python -m tools.fw_study_1b.verify
python -m tools.fw_study_2.verify
python -m pytest -q tools/fw_study_2
```
