## Items 3 and 5. AVL controls, matched lift and timing

The plain tapered wing and V-tail come from the Optimizer's frozen v1.2 [VTailSample.geometry(dv=None)](../aircraft/vtail_sample/aircraft.py) at base revision `030e75e3d6daecebf20693aff3dcce72ceec5b73`. This is an independent solver probe. The WingBuilder geometry in item 2 comes from the Phase 0 source and has a conventional tail. The spec fixture has an SD7037 wing, NACA 0009 tail with 38° dihedral, and no winglet. The probe uses a simplified full-tip aileron, mirrored with opposite gain, from projected station 0.5331 m to the tip with a fixed 75% chord hinge, and uses the existing 73% chord hinge across each ruddervator. It combines two collinear outer wing panels to avoid identical repeated AVL CONTROL cards at their shared station. The original station's chord is within 0.5 µm of the interpolated value. Both solver inputs use the combined geometry. The AVL input represents the tail as two explicit halves for independent gains.

Reference area was 0.357501 m², MAC 0.201333 m, projected span 1.798492 m, and moment reference (0.445, 0, 0) m in geometry axes. The runs use AVL 3.40, AeroSandbox 4.2.10, NeuralFoil 0.3.3 and Python 3.12.13, at 9.1 m/s in the AeroSandbox default sea-level atmosphere. The neutral load comparison uses 12 lifting-line strips per geometry interval and the AeroSandbox smoothing parameter `vortex_core_radius=1e-4`. The [integration review](REVIEW_aerosandbox-integration_2026-11-28.md) describes its length-dependent physical effect. AVL uses 24 cosine strips per wing half, 16 per tail half, and 12 cosine chordwise panels per strip. The operating point is a solver fixture at aircraft CL = 0.65, equivalent to about 11.79 N of lift. The fixture has lifting surfaces only. Its numbers cannot establish mission R7 or R10.

### Control checks

Each AVL run used `asb.AVL` and its single control variable fixed at 1. The controls were tested in separate runs at the neutral matched-lift AVL angle of attack, using the aileron's mirrored gain sign or the two explicit tail gains. AeroSandbox VLM ignores control deflections.

| Check | Result |
|---|---|
| Ailerons, right down / left up 20° and reversal | Body-axis roll coefficients −0.109490 and +0.109490 |
| Roll-rate damping | Body-axis finite difference from `pb/(2V) = ±0.05` gave −0.552800 per unit helix angle. AVL separately reported stability-axis `Clp` of −0.546307 |
| Roll equilibrium | `pb/(2V) = −0.198064` for right-down aileron, from minus the aileron roll coefficient divided by roll damping. A run at that rate and command gave a body roll coefficient of +0.000010 |
| Symmetric ruddervators, 10° up and 10° down | Pitch coefficients +0.158350 and −0.362850, yaw coefficients zero to the printed precision |
| Neutral ruddervators, +10° and −10° sideslip | Body yaw coefficients +0.014090 and −0.014090, body side-force coefficients −0.039460 and +0.039460 |
| Differential ruddervators at +10° sideslip | Right gains −30°, 0°, +30° with opposite left gains gave yaw coefficients −0.039850, +0.014090, +0.068070. Interpolated right/left −7.83648°/+7.83648°, with −0.000010 residual in a separate run |
| Differential ruddervators at −10° sideslip | Same sweep gave −0.068060, −0.014090, +0.039850. Interpolated right/left +7.83648°/−7.83648°, with +0.000010 residual |

In AVL's standard right-handed body axes, X points forward, Y right and Z down. Positive beta brings the relative wind from the right. The restoring yaw coefficient is positive because the nose turns right into that wind. Right ruddervator trailing edge down and left trailing edge up move the tail left, also producing positive yaw. Thus the yaw command that holds positive beta calls for right up and left down. The symmetric checks establish that trailing edges up pitch the nose up.

The run-file export needs care for multi-section controls. In 4.2.10 the wrapper copies each inboard section's CONTROL card to the next section. Direct export of every control-bearing adapter station can duplicate cards at interior sections and extend a control beyond its outboard limit. Preserve the WingBuilder control bounds and validate the generated AVL cards before using that path for authority verdicts.

### Matched-lift wing loading

Controls neutral in both solvers. AVL's public `run_command` imposed CL and requested `FS` output. Lifting line solved for alpha. For each wing strip, the probe reconstructed the inviscid force from vortex strength and local velocity. AVL 3.40's `aero.f` defines the local lift direction for `FS` column `cl` by normalizing the cross product of the stability-axis stream and the strip span direction in the YZ plane. The probe projected lifting-line forces onto that direction using the lifting-line angle of attack and the wing panel dihedral. Both aircraft totals reached CL = 0.6500000. Lifting-line alpha was 4.20755° and AVL alpha was 4.04755°. For the separate global wing-only comparison, projecting the lifting-line vortex forces into global wind lift gave an aircraft-referenced coefficient of 0.620566. Summing AVL's stability-axis `CLsurf` over both wing halves gave 0.636060. The tabulated ordinate is local lift per projected span divided by dynamic pressure, a length in metres. Both distributions were interpolated at the same ten right-half-span stations.

| Fraction of projected semispan | Lifting line (m) | AVL (m) |
|---:|---:|---:|
| 0.05 | 0.152868 | 0.159781 |
| 0.15 | 0.152179 | 0.158770 |
| 0.25 | 0.150747 | 0.156659 |
| 0.35 | 0.148789 | 0.152925 |
| 0.45 | 0.140271 | 0.144986 |
| 0.55 | 0.128611 | 0.133419 |
| 0.65 | 0.115516 | 0.119940 |
| 0.75 | 0.102202 | 0.104443 |
| 0.85 | 0.085923 | 0.084933 |
| 0.95 | 0.059856 | 0.053612 |

RMS difference across these stations was 3.83% of the AVL station RMS. The largest absolute difference was 0.00691 m at 5% semispan. Lifting line predicts less loading inboard and more near the tip; the difference at 95% semispan was 0.00624 m, or 11.6% of AVL there. This comparison covers a plain wing at one lift coefficient.

### Timings and reproduction

One complete lifting-line `planeopt.aero.trim` call took **1.369 s** in a warm Python process, with the existing default of four strips per geometry interval. The timed path included repeated lifting-line evaluations to satisfy lift and zero pitching moment, plus the final drag evaluation. It converged to alpha 4.75015°, ruddervators −4.75235°, CL 0.6500000 and CD 0.0316104. An untimed rerun verified `|Cm| < 10⁻⁶`. One prescribed-state **AVL wrapper run took 0.321 s**, including geometry and airfoil file output, process startup, solver and result parsing. Imports, fixture construction, matched-lift search and the control sweeps were outside the timed calls. Host was an Intel Core Ultra 9 285H under WSL2 kernel 6.18.33.2, with `OPENBLAS_NUM_THREADS=1`. A repeat while other spike runs and the regression suite were active measured 3.789 s and 0.807 s respectively.

AVL was built from the official [MIT AVL 3.40b source archive](https://web.mit.edu/drela/Public/web/avl/avl3.40b.tgz), SHA-256 `6d62e563578b79795a84958cfe4e221a4c9847fbeb4a821d45bc049934fc6a90`. Its banner reads version 3.40. Installed `gfortran` and `libx11-dev` through WSL root; GNU Fortran version was 15.2.0. The build uses the bundled matrix solver and otherwise unmodified sources. Run from WSL after `wsl.exe -u root -- apt-get install -y gfortran libx11-dev` from Windows:

```bash
mkdir -p ~/opt/avl340b ~/.local/bin
cd ~/opt/avl340b
curl -fsSLO https://web.mit.edu/drela/Public/web/avl/avl3.40b.tgz
printf '%s  %s\n' 6d62e563578b79795a84958cfe4e221a4c9847fbeb4a821d45bc049934fc6a90 avl3.40b.tgz | sha256sum -c -
tar xzf avl3.40b.tgz
cd Avl
make -C plotlib gfortran
make -C eispack -f Makefile.mingw EISLIB=libeispack.a
make -C bin -f Makefile.gfortran BINDIR="$HOME/.local/bin" \
    MATRIX=matrix.o MLIBS= PLTOBJ=../plotlib/libPlt_gSP.a \
    FFLAGS="-O -m64 -fallow-argument-mismatch"
printf 'quit\n' | ~/.local/bin/avl
```

Use the [detached MVP-0 worktree and locked environment](MVP_SPIKE.md#reproduce-the-gate-measurements) for the aerodynamic probe.

```bash
cd ~/repos/Optimizer-mvp0-replay
OPENBLAS_NUM_THREADS=1 .venv/bin/python tools/mvp_spike_avl.py --avl ~/.local/bin/avl
```
