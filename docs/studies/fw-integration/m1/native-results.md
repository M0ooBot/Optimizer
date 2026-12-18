# M1 native component result

The first native verification used the frozen B19 export, catalog and workbook unpack described in the integration fixture inventory. The warm forward expected installation has 0.919195773 kg mass and CG at (0.306493619, 0, 0.007493010) m in geometry axes. Both cases run at 12 m/s, 20 °C and 1.182845156 kg/m³. They use identical installed mass and moment reference. The bare control suppresses the fin aerodynamics.

| Result | Finned | Bare aerodynamic control |
| --- | ---: | ---: |
| Achieved FT lift, N | 9.014245 | 9.014245 |
| Total AVL drag, N | 0.20824 | 0.39187 |
| Alpha, deg | 5.89444 | 5.69775 |
| Symmetric elevon command, deg | 4.86756 | 11.05624 |
| Native strips | 380 | 308 |
| Trim iterations | 4 | 3 |
| AVL invocations / operating points | 1 / 1 | 1 / 1 |
| Lifting-line attempts | 0 | 0 |
| Maximum force closure residual, N | 0.00007991 | 0.00012897 |
| Closure tolerance, N | 0.00108912 | 0.00108912 |
| First native elapsed, s | 35.40 | 18.60 |

The achieved lift uses the archived five-decimal FT coefficient CLtot = 0.41383 and full-precision dynamic pressure times reference area of 21.782484058 N. AVL CPOML supplies leading-edge boundary vertices in solver geometry axes. FT supplies global body and wind force coefficients, while FSB supplies signed body components for each strip. The adapter scales FSB by dynamic pressure and native STRP area and checks closure against FT in both frames. The output includes separately labeled Trefftz induced drag. The run is an attached-flow, matched-normal-force and zero-pitch-moment observation. It has an axial drag imbalance and does not represent a steady glide equilibrium or establish a requirement verdict.

AVL printed CDCL warnings on the generated zero-profile-drag cards. The raw stdout preserves them and the solver result includes their count. These component timings refer to the native child and do not include snapshot, capture or publication. The first pass preserved both raw solver directories in WSL at `~/.local/share/planeopt/fw-m01-native/native-first.tar.gz` with SHA256 `51c288ae1e7f5218d73c894409b6ada7ac2de4e2247c3bd70a0b6f38b01aa5c0`. The first diagnostic used absolute airfoil sidecar paths. The adapter subsequently wrote relative paths and rechecked both arms through the public native call.

The stock AVL 3.52 executable is `/home/m0obot/fw0-avl-build/AVL3.52rel09032025/bin/avl` and its SHA256 is `fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a`. Both arms used WSL2 kernel 6.18.33.2-microsoft-standard-WSL2 on logical CPU 0 with the OpenBLAS, OpenMP and MKL thread settings set to one. The Python virtual environment used AeroSandbox 4.2.10.

Run the native verification after verifying and unpacking the fixture.

```sh
PYTHONPATH=src PLANEOPT_M1_B19_DESIGN=/tmp/fw-m0-b19/inputs/designs/flying-wing-1 \
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
taskset -c 0 ~/.venvs/fw3-clean-full/bin/python -m pytest -q tests/test_fw_successor_native.py
```

The first automated suite passed four tests in 58.58 s. The review run passed 28 combined native and planner tests in 62.69 s on logical CPUs 16�23 with the same one-thread settings. Both native arms reproduced the archived strip counts and force closure under AVL 3.52. The adapter verifies the stdout version banner, checks FT counts against STRP, checks stability trim and derivative records, and validates the CPOML grid and pressure records. The review suite also checks successful-spawn accounting, cutoff before dispatch, native timeout and native crash classification.

The workbook puts the motor origin at x = 394.7 mm, and the thrust point and propeller station at x = 427 mm. The axial projections of the motor catalog envelope and nominal propeller disc overlap the uncut root chord. The propeller record has a nominal 254 mm diameter with the catalog yoke and lacks verified swept axial geometry. Actual interference and required trim of the wing skin, spar and other structure remain unresolved. W9 stays open pending actual motor and propeller CAD and 15 mm post-cut disc clearance. W10 stays open. The mass and aerodynamic inputs retain the uncut geometry.
