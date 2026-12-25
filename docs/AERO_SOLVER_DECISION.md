# Which solver we use for aerodynamics

25 December 2026 · Issue #32 · Direction agreed. Only step 1 is in the evaluator so far

**AVL becomes the main solver for every aircraft, with or without a tail.** NeuralFoil supplies the aerofoil data, corrections cover the body and the tail, and flow5 checks final designs. The lifting line is retired once AVL has taken over its jobs.

**AVL is not proven to be the most accurate.** On pitch, the wind tunnel tests cannot clearly separate it from flow5 or the lifting line. We choose it because it already handles trim, controls, roll and yaw for all our aircraft, and nothing we tested was clearly better.

## Why

- **The solver is not the largest error.** Every method makes the tail too strong, and our body term is too large. Both need fixing whichever solver we use.
- **flow5** gave no reason to switch. With a real body its error is smaller without a tail, 0.017 against 0.026 in dCm/dCL, and larger with one, 0.024 against 0.010. Our body mesher only handles a round, centred body without sideslip. [Study](studies/flow5-body-678/README.md)
- **The lifting line** has slope errors about as large as AVL's. But its static margin on `vtail_sample` swings between 8 and 21% with incidence, where AVL gives 12 to 15%. An optimizer could chase those swings. We have not proven them false. [Study](studies/lifting-line-tunnel/README.md)

## Steps

- [x] **1. `CLAF` 1 on every AVL section.** The old rule stays available as a sensitivity check. No B06 or B19 verdict changed. [Study](studies/claf-default/README.md)
- [ ] **2. Line up the wing and tail strips** for aircraft with a tail. Today's layout moves dCm/dCL by about 0.02 on Report 678.
- [ ] **3. Replace the body term and correct the tail strength together.** Today's body term hides the tail error. Fixing the body alone would predict 0.03 to 0.045 too much stability on two of the tunnel models, which is the unsafe side. The [strip body estimate](studies/flow5-body-678/strip_body.py) is promising but has been tried on one model only. Test both corrections on other models before using them.
- [ ] **4. Move static margin and trim to AVL** for aircraft with a tail, with a band that covers the remaining tail error.
- [ ] **5. Take stall loads from AVL strips** and compare them with NeuralFoil's section limits. The flying-wing check still uses lifting-line loads. Then retire the lifting line.

Each step needs its own check before it changes a verdict.

## Before the first flight of FW v1

1. Export its geometry. `designs/flying-wing-1` has none today, so nothing here has been run on it.
2. Run it in AVL under both `CLAF` settings and in flow5, with neutral and deflected elevons.
3. Look for a CG that passes under both settings with the bands. B06 and B19 have none.

## What would change this

- The corrections in step 3 fail on other tunnel models.
- We start designing aircraft with large or unusual fuselages.
- Low-speed tunnel data favours another method. Most of today's evidence is at Reynolds numbers of 1.5 to 3 million, far above ours.
