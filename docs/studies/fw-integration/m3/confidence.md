# What supports the B19 numbers?

M3 supplies reproducible calculations for the frozen, uncut B19 model. Each number inherits the scope of its case, polar and load model. The reported precision reflects numerical bookkeeping. The available measurements constrain only part of the aerodynamic uncertainty.

## Numerical integrity

The stock AVL reference uses 12 chordwise panels, the actual fixture CG and the corrected native strip mapping. M3 isolated a stock AVL 3.52 process-reuse defect that changed the same-state pitch moment by about 0.00019 N m and moved a pitch-rate derivative. The direct reference now captures each operating point in a fresh process. Check force and moment closure, local strip support and control signs in the case evidence. Dependent drag and power require every strip. At 8 m/s the primary −7° to +8° lookup leaves full-thrust axial excess and level electrical demand open. The +9° study is a separate sensitivity. [Native control and capture](direct.md) · [Primary and sensitivity replay](history.md) · [Expanded case records](expanded/expanded-results.md)

At 8 m/s on a 15° flight path, **2.07055236 m/s** is the kinematic vertical component `8 × sin(15°)`. The fresh-process reference reported **2.91694075142761 N** modeled thrust for the separate steady-climb equilibrium of the uncut model. The expanded case records give electrical demand and balance residuals. Actual climb capability depends on the aircraft delivering the forces, moments and power assumed in that equilibrium. [Expanded case records](expanded/expanded-results.md) · [Historical 8 m/s lookup gap](../../fw-launch-b/README.md#the-8-ms-lookup-gap)

## Cross-model comparison

The historical flow5 study held three saved Study 2 trim conditions at matched lift. Replacing AVL induced drag with the fine flow5 result changed that term by +0.53%, +0.54% and −0.63% at 8, 10 and 12 m/s. The adjusted axial residuals stayed within the study's 0.015 N tolerance while pitch still came from AVL. Substituting flow5 pressure moments at its own matched incidence would have left −0.102, −0.148 and −0.198 N m pitch residuals. Changing the flow5 elevon transition reversed the sign of the 8 m/s induced-drag difference and changed the cruise pitching-moment coefficient from −0.03056 to +0.01949. The geometry translation, reference and mesh sensitivities leave the pitch disagreement unresolved. The study tests model compatibility for those three saved states. [Matched lift](../../fw-flow-b/README.md#matched-lift) · [Remaining disagreement](../../fw-flow-b/README.md#remaining-disagreement)

The bare-neutral 8 m/s VSM sweep reproduced the archived supported points through 6°. Support is partial from 8° onward and the local limit, wing peak and W7 remain open. Its neutral bare-wing setup supplies no installed stall measurement. [M3 VSM replay](vsm.md)

## Measurements and the installed aircraft

In the measured clean MH45 comparison, six of ten cruise points met the per-point 15% drag target. Mean absolute relative error was 11.65%, and the four misses underpredicted measured drag by 15.50% to 23.56% at Reynolds numbers 60,900 and 101,100. Those errors apply to the tested clean sections and lift demands. They do not quantify a whole-wing or installed-aircraft error band. The model's drag and power depend on deflected surfaces, finish, hinge gaps, installation interference and propwash for which this comparison provides no measurement. [M2 clean MH45 assessment](../m2/profile.md#clean-mh45-accuracy) · [Measured section comparisons](../../fw-drag-b/README.md#accuracy-limit)

The balance audit gives the CG, thrust vector and thrust moment used for the model. The physical values depend on as-built mass and CG, inertia, control travel and alignment, and the final motor, thrust line and disc locations. The model uses the uncut fixture for both mass and aerodynamics. Installed thrust and electrical draw depend on airspeed, battery voltage under load and the actual motor, propeller and cutout. W9 stays open pending final CAD clearance, including 15 mm disc clearance after cutting. [Balance and installation audit](balance.md) · [Mission acceptance scope](mission-protocol.md)

## Validation sequence

1. Freeze the as-built geometry and installation after the CAD cutout. Record mass, CG at each battery station, available inertia, actual signed elevon travel, motor and thrust-point stations, disc station and minimum clearance. Rebind the model to this configuration.
2. Measure installed thrust, RPM, voltage and current under load. Cover the speed and power ranges used by the trim model and record the test uncertainty. Compare against the modeled thrust and electrical demand separately from drag.
3. Compare repeatable, instrumented observations at matched mass, CG, atmosphere, airspeed, control and power. Use power-off glide and trim to constrain drag and balance, followed by controlled powered steady points to check power and climb. Record airspeed and vertical rate independently, with uncertainty in both. Expand toward the low-speed cases only after the test program has established the applicable operating envelope.
4. Set comparison tolerances before testing and preserve repeat observations and residuals by condition. Use observed discrepancies to update uncertainty on drag, power and margins and use separate cases to check any calibration. Treat unresolved regimes and installation outcomes as open.
