# B19 · Launch screen B

14 December 2026 · [Architecture](../../FW_SOLVER_ARCHITECTURE.md#decision-1e--static-thrust-and-two-airborne-launch-checks) · [Primary evidence](combined.json) · [Span loads](strip-loads.csv)

**The model supports steady climb at both airborne test speeds. Hand release remains unverified.** The screen starts with the aircraft already moving through the air. It supplies no evidence about acceleration from a running release, ground clearance, recovery from a disturbance or physical stall onset.

The frozen uncut B19 has a warm-day expected mass of 0.9192 kg, weight of 9.014 N and forward CG at 306.494 mm. Static thrust was 8.706 N at 128.94 W, giving a thrust-to-weight ratio of 0.966 against a minimum of 0.50. The installed electrical model reported no limit violations. The propeller installation is uncalibrated and motor ratings are time limited.

| Quantity | 8 m/s | 10 m/s |
|---|---:|---:|
| Available full thrust | 7.136 N | 6.510 N |
| Full-throttle electrical power | 135.73 W | 135.66 W |
| Wing angle of attack at full thrust on a 15° path | 11.73° | 7.97° |
| Symmetric elevon at that condition | −4.03° | +0.94° |
| Original profile coverage at that condition | 189/190 | 190/190 |
| Excess axial force on that path | +4.19 N with extended lookup | +3.67 N |
| Required thrust for steady 15° climb | 2.916 N | 2.822 N |
| Electrical power for steady 15° climb | 50.00 W | 55.39 W |
| Vertical speed in steady 15° climb | 2.07 m/s | 2.59 m/s |
| Power-off reference elevon at zero path angle | −1.75° | +2.69° |

The 15° limit is a flight-path angle. Both reduced-thrust equilibria met the original profile coverage and force and moment tolerances. The vertical speed is airspeed times the sine of that angle. Both exceed the 1.5 m/s project target under the model assumptions. Full thrust left positive excess axial force, so those rates do not predict maximum climb. The power-off reference balances lift and pitching moment only.

## Control margins and cost

The tightest pitch case was 8 m/s at full thrust. The −4.03° command plus the adverse 2° model band used 6.03° against the 6.67° pitch allocation, leaving **0.63°**. At 10 m/s the tightest margin was 1.98° in the power-off reference.

Across this subset the common differential travel was 13.97°. Direct AVL checks at both signs of the 0.07 wingtip helix target and three pitch settings per state balanced all 48 primary settings. The largest demand was 7.64°, leaving at least 6.33° of local differential travel. The six supplemental roll checks on the corrected 8 m/s level state also balanced. A smaller travel allowance from other mission points could change this conclusion.

**The exhaustive roll matrix alone took 272 seconds.** Eight concurrent sessions made 136 AVL calls for the primary roll checks. The primary trims used 30 direct states separately. The 8 m/s trim batch took about 205 seconds and the 10 m/s cases ran partly in parallel. The elapsed span from first AVL setup to the last roll result was about 8½ minutes, including interactive staging and the lookup investigation. The supplemental level check and roll replay overlapped other work. This was an isolated research trial on WSL, with no claim of a repeatable production timing. Before adopting it for routine solves, benchmark a smaller set of initial control probes against this reference. Keep unchecked settings open.

## Offline roll estimate

The [offline replay](roll_screen.py) uses the [eight original AVL trim outputs](roll-trims.zip) to estimate signed differential commands before reading the directly balanced commands. It rotates stability-axis rate and control derivatives into the body axes used for the roll check. With the nominal derivatives held fixed over the pitch band, it predicts one command per sign per trim. The [48 comparisons](roll-screen.csv) include the original incomplete drag cases solely to check numerical roll demand. Their unresolved status is unchanged.

| Speed | Largest absolute command error | Estimated smallest travel margin | Direct smallest travel margin |
|---|---:|---:|---:|
| 8 m/s | 0.00494° | 6.336° | 6.332° |
| 10 m/s | 0.00386° | 6.481° | 6.479° |

Both approaches identified the power-off reference as the most demanding trim at each speed. The estimate tied all three pitch settings within those cases. Direct checks placed the smallest margin at the −2° pitch offset at 8 m/s and +2° at 10 m/s. Keep both band edges in the first reduced-work benchmark.

The existing direct solver first evaluates each signed helix at zero differential command, then tests its own first command. That first command missed the final value by up to 0.09449° and required another call in 40 of 48 settings. The new estimate uses only the saved trim state. Its small command errors do not prove that a direct check at that command will meet the rolling-moment tolerance.

Run `python roll_screen.py` to regenerate the CSV without invoking AVL. This is a retrospective comparison within one model on one symmetric aircraft with substantial spare travel. No new solve time was measured. The [proposed integration benchmark](../../FW_SOLVER_ARCHITECTURE.md#decision-1f--estimate-roll-demand-first) must check other aircraft and small margins.

## The 8 m/s lookup gap

The original NeuralFoil table spans local section angles from −7° to +8°. At full thrust, a deflected strip at 244.53 mm needed a section lift coefficient of 0.72266. At the upper endpoint the model gave 0.71097. The [diagnostic sweep](gaps.json) located the match at 8.12°. The original full-throttle axial check remains unresolved. A [separate +9° sensitivity](window-results.json) supplied the missing entry on the same continuous increasing branch. It also filled three power-off gaps and allowed a fresh 8 m/s level trim at 0.600 N thrust and −1.95° elevon. The [updated level roll checks](window-roll.json) use that corrected trim.

![B19 lift per projected span for the power-off reference and two thrust settings](loading.png)

The dot marks missing profile drag in the original table. The underlying AVL forces exist. The [CSV](strip-loads.csv) retains the primary eight states, including the incomplete 8 m/s level attempt. It covers both sides and the fins. The plotted curves use wind-axis force from AVL body-axis strip outputs divided by projected strip width. The total lift of all 380 strips agrees with the aircraft result within 0.001 N in each case.

## Scope

This trial uses direct stock AVL for forces, pitching moment, control response and Trefftz induced drag. [NeuralFoil B](../fw-drag-b/README.md) supplies matched section profile drag on the deformed sections at the original 0.50 confidence floor. No lifting-line or XFOIL fallback ran. The planned flow5 coupling remains untested here. Attached flow at the required angles, especially near 12–13° at 8 m/s, is unverified. The pitch and roll results describe numerical control demand under that assumption. The full W4 roster, W5 authority, W7, W9 and W10 stay open. Final CAD must resolve installation and the 15 mm disc clearance. No cutout is included in mass or aerodynamics.

## Reproduction

Run `python verify.py` in this directory for an offline check. For numerical reproduction, use the [pinned Study 2 checkout](https://github.com/M0ooBot/Optimizer/tree/a78b47fbd62a3b83396267892227eb41eb526409), its solver environment, stock AVL on PATH, one math thread and `PYTHONPATH=src:.` from that checkout's root. Use a fresh Linux output path for each run. The [serial replay](replay.py) accepts the output directory as its sole argument and writes the primary cases to `results.json`.

The recorded run used the four completed 8 m/s records from the serial worker and [independent workers](parallel.py) for all four 10 m/s cases. The redundant serial 10 m/s calculation was interrupted after the work was dispatched separately. Only the independent 10 m/s cases enter the primary report. The roll phase combined the eight states and saved `combined.json`. The [plot and table](loading.py) use the same split directories.

The [lookup audit](inspect_gaps.py) takes the output directory and the name of the four-case 8 m/s file. The [window check](window_check.py) and [supplemental roll replay](extra_roll.py) take the split output directory. The numerical checks use 0.003 N normal, 0.0003 N m pitch and 0.01 N axial tolerances for steady equilibrium. Preserve unsupported states even when a later sensitivity supplies a solution.
