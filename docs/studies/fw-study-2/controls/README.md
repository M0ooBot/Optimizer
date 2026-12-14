# Regression control replays

These checks use the unchanged benchmark at 017941d6 on four logical CPUs in a shared WSL session. They measure correctness. The [protocol](PROTOCOL.md) fixes the expected outcomes. The 60-second screen target remains visible, although other experiments were active and the historical run had a different CPU budget.

## B06

Both [public requests](b06.jsonl) passed the [offline evidence audit](b06-audit.json). Without a stall guard the screen returned inconclusive, with 17 conditional blocks. With the fresh 8.788985 m/s warm expected W7 estimate it reported a blocked grid at all 17 stations. Each request used 17 AVL attempts with no extra native calls and no missing station. Each missed 60 seconds, taking 105.09 and 110.39 s respectively. No full flight evaluation was requested for B06. This control cannot measure false exclusions.

The frozen local evaluation inputs matched the [B06 revision](https://github.com/M0ooBot/Optimizer/tree/0cc24c4a122885c07a5ffc4e9c1c4145e2b3c5ae/designs/fw1-b/flying-wing-1) byte for byte across the 71 geometry files, workbook, intent and all 23 catalog JSON files. I checked a fresh git archive of that revision with recursive file comparisons. Omit catalog sources. The evaluation fingerprint is `3252acebc563197adb109905ea525fe79d7193e844fbd093ec0099d16ec48264`. Input paths in the records refer to temporary copies. The [original application fixture instructions](../../../FW_RUNTIME_FIXTURES.md) give the command lines. Set the CPU limit to 4 and use `--repeats 1` on both B06 commands. To check just the saved results in the project environment use

```sh
python tools/benchmark_fw_screen.py audit-b06 docs/studies/fw-study-2/controls/b06.jsonl /tmp/b06-check.json --repeats 1 --expected-avl-sha256 fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a
```

## Compact controls

The [archived catalog](compact-historical-catalog.tar.gz) is the historical test input, retained solely for replay. Current component approvals remain unchanged. Extract into a fresh working directory and copy the checked-in [compact](../../../../tools/data/fw3-runtime/compact) and [aerodynamic-end](../../../../tools/data/fw3-runtime/compact-aero-cg) inputs under its designs directory. Run the two control commands from the fixture instructions with a four-CPU limit. Full verification, including boundary work, precedes the guarded comparison. Passes refer to the sampled numerical CG matrix only.

### Results on the original stations

| Control | Full passes | Screen survivors | Unresolved on screen | Passing stations discarded | Guarded screen, s | Full verification, s |
|---|---:|---:|---:|---:|---:|---:|
| [Compact](compact-parity.json) | 5/5 | 5 | 0 | 0 | 6.87 | 320.70 |
| [Aerodynamic ends](aero-parity.json) | 26/33 | 29 | 4 | 0 | 11.25 | 1,207.96 |

Both top choices passed full CG verification. Guarded values agreed with the corresponding samples of the full evaluation at all 38 original stations. The aerodynamic-end screen's unresolved indices were 0, 1, 31 and 32. Three further retained stations, indices 2, 3 and 30, failed deeper checks. The 26 passes ran from index 4 through 29 inclusive. The short screen times do not measure verification. These two archived numerical controls use the benchmark's core path. B06 and the B19 development timings use public client requests.

To reproduce the comparisons without a solver, extract the [compact records](compact-raw.tar.gz) and [aerodynamic-end records](aero-raw.tar.gz) into the same empty directory. With that directory assigned to `d`, run the two checks from the checkout root. Both commands reproduced the published parity files byte for byte after extraction.

```sh
python tools/benchmark_fw_screen.py parity "$d/compact-screen.json" "$d/compact-verification.jsonl" "$d/compact-stations.json" "$d/compact-check.json"
python tools/benchmark_fw_screen.py parity "$d/aero-screen.json" "$d/aero-verification.jsonl" "$d/aero-stations.json" "$d/aero-check.json"
```
