# MVP-0 feasibility results

November 28, 2026 · Designer review before MVP-1

The Optimizer can read the archived Wing B geometry, preserve its continuous winglet, and run a lifting-line analysis. On a separate plain-wing V-tail fixture, AVL reproduced the expected roll and yaw responses. The live SAE design trial still depends on WingBuilder creating a revision with a V-tail, independent ruddervators and verifiable spar clearance.

## Reproduce the gate measurements

The three probes used the Optimizer at commit `2e9b134`. Create a detached worktree
with its own locked environment so later aerodynamic changes do not change the
archived measurements. Run these commands from an Optimizer checkout containing
the commit.

```sh
git worktree add --detach ~/repos/Optimizer-mvp0-replay 2e9b134
cd ~/repos/Optimizer-mvp0-replay
UV_PROJECT_ENVIRONMENT=.venv uv sync --locked --all-extras
```

Run each experiment from that worktree using the commands linked below.

## Results by experiment

| Experiment | Result | Evidence and reproduction |
|---|---|---|
| WingBuilder capabilities | The pinned Phase 0 tool can vary a seeded planform and place a straight hinge. The archived spar result applies to the unblended Wing B parent. Candidate creation, twin physical ruddervators and candidate-specific spar evidence remain open. | [Capability audit, sources and proposed changes](MVP_SPIKE_GEOMETRY.md#capability-at-the-inspected-revision) |
| Geometry fidelity | Both the plain taper and the continuous Wing B blend ran through lifting line and neutral AVL. The largest sampled distance from the analysis skin to the STEP skin was **1.016 mm** on Wing B (4,715 points) and less than 0.000001 mm on the plain taper (2,255 points). The largest mismatch at corresponding Wing B rib coordinates was **3.239 mm**. The open winglet fixture excludes the manufactured tip closure. | [Geometry measurements](MVP_SPIKE_GEOMETRY.md#measured-geometry) · [Geometry probe](../tools/mvp_geometry_spike.py) |
| AVL controls and loads | Opposite aileron commands gave opposite roll moments. A separate run verified the predicted equilibrium helix angle (magnitude 0.198). At ±10° sideslip, opposite ruddervator commands of magnitude 7.84° gave a residual yaw coefficient of magnitude 0.00001. At aircraft CL 0.65, the two solvers' wing loading differed by 3.83% RMS across ten semispan stations. | [AVL setup, sign checks and loading](MVP_SPIKE_AVL.md) · [Control and load probe](../tools/mvp_spike_avl.py) |
| Static margin at trim | The archived low-alpha sign change disappeared when re-trimmed at matched lift. The frozen 1.8 kg spec at 10.5 m/s gave fitted margins of 0.227, 0.221 and 0.219 across three meshes. The historical fit varied by 0.0086 across meshes against a 0.002 tolerance. The probe omitted thrust moments, so power-on R5 remains open. Tail-tip Re 46,000 corresponds to 6.11 m/s, below the modeled stall speed at that weight. The reduced-lift probe found a separate high-alpha sign change when the fuselage moment correction was included. | [Remeasurement and limits](FINDINGS.md#221-the-pitch-stiffness-sign-change-disappears-at-the-historical-points-held-trim) · [Margin probe](../tools/spike_vtail_margin.py) |
| Runtime | On the plain V-tail fixture in WSL, one complete lifting-line trim took 1.37 s and one AVL wrapper run took 0.32 s. Both runs took longer under concurrent load. | [Timing conditions and installation](MVP_SPIKE_AVL.md#timings-and-reproduction) |

The control probe used the Optimizer's frozen V-tail geometry with a simplified aileron. The geometry probe used WingBuilder's archived horizontal-tail fixtures. Multi-section controls still need a verified conversion for the AVL input file. AeroSandbox's current writer can duplicate a control at shared stations or carry it beyond the physical hinge endpoint. The neutral geometry runs cleared the control cards. The mission's control-authority verdicts require a check of the actual candidate and its exported control extents.

## Decision for the designer

After receiving the spike findings on November 28, the designer authorized the independent Optimizer work through MVP-4. The live trial still needs an issued WingBuilder candidate, propulsion approval and confirmation of P1. [Recorded gate decision](PLAN.md)

For the later aircraft trial, WingBuilder needs to supply the following evidence tied to the same candidate revision:

- Wing and tail section placements, profiles and the blended-tip geometry, with a declared span for the manufactured closure.
- V-tail installation angles and distinct left and right ruddervator hinges, directions, travel and mixing, plus the direction and travel of each physical aileron.
- A straight carbon-tube check identifying stock, length, bore allowance, installed axis and wall clearance. Show the tube crosses every print joint from the root, engages the tip piece by the required length, and allows each piece to fit the print build height. Record the geometry revision checked.

The geometry report lists the smallest proposed changes identified at the inspected revision. Implementation of those changes requires separate designer approval under section 9 of the plan.

## Verification

The default pytest run passed 675 tests, skipped 12 and deselected 15. Each of the 12 slow regression tests also passed across targeted and suite runs. The three opt-in legacy optimizer solve tests were excluded. The geometry, AVL and held-trim probes were run separately on the pinned inputs described above. Fresh Sol reviewers checked each implementation, reproduced the solver findings and verified the Wing B root-ring distance against the source STEP.
