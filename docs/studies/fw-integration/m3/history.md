# M3 historical evidence replay

The offline replay used the original M1 and launch evidence. It invoked zero solvers and preserved the source archives.

## M1 cruise strip recovery

Both captured M1 B19 finned cruise runs retain checksummed STRP bytes and 380 indexed strips. Recovery uses the native AVL heading and checks every row against the committed strip ID, surface, leading edge, chord and area. The first strip recovers local lift coefficient 0.2364643, normal lift coefficient 0.2365292 and local drag coefficient 0.0478879. The recovered rows retain the original FSB force components. The original stored coefficient fields are preserved in the archive. [M1 archive and original replay](../m1/benchmark.md#replay-without-solvers) · [M2 mapping](../m2/avl.md#published-strip-coefficient-caveat)

When STRP bytes are absent, the offline view marks the three coefficients unsupported and leaves them null. The profile regression tests feed both the M1 column shift and null coefficients through the profile entry point. Both fail before drag matching and therefore supply no profile budget to dependent power.

## Archived launch comparison

| 8 m/s state | Original −7° to +8° lookup | −7° to +9° sensitivity |
| --- | --- | --- |
| Full thrust at held 15° path | 189/190 strips. Axial excess unresolved. | The recovered strip gives 4.187459 N excess at the same held path. |
| Power off | 187/190 strips. Numerical aerodynamic reference. | Three extra strips supply the missing profile drag. |
| Steady climb at 15° | 190/190 strips. Axial residual −0.004593 N. | Original steady-climb evidence retained under its own lookup. |
| Level | 188/190 strips. Equilibrium unresolved. | 190/190 strips. New equilibrium trim at 0.600 N thrust and −1.954° pitch command. |

The archive supplies six diagnostic signed roll rows for each of eight primary launch states, including six using the original incomplete 8 m/s level attempt. Those six identify numerical control demand at that attempt. Diagnosis does not close the parent level equilibrium or grant roll authority. The sensitivity level trim has its own six rows. Regression tests reject a cross-lookup prior before dispatch and reject mixed-lookup batches in mission reduction. They also reject explicit bindings that disagree with the evaluator’s actual policy and reject altered prior observations before roll evaluation or cache reuse. [Launch states and archive](../../fw-launch-b/README.md#the-8-ms-lookup-gap)

The launch replay checks 0.003 N normal, 0.0003 N m pitch, 0.01 N axial and 0.00002 rolling-moment coefficient residual. These are the historical launch numerical tolerances. The flow5 sensitivity uses its own protocol. The original archive uses 190 profile entries per state on its symmetric reference and retains 380 AVL strip-force rows per state.

Run from the repository root with the project Python environment. The replay checks the LF-normalized SHA-256 of the four launch source tables and checks 3,040 launch strip-force rows. The regression tests compare the replay to the committed result, which retains the original 48 plus six supplemental roll rows in its output. [Replay record](history-replay.json)

```sh
PYTHONPATH=src:.:tools python tools/fw_m3_history_replay.py /tmp/history-replay.json
PYTHONPATH=src:.:tools python -m pytest -q tests/test_fw_m3_history.py
```
