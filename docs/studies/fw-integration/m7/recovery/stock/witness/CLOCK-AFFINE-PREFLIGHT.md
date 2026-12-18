# Prospective Windows clock trend preflight

At each fresh startup, entry, release and close checkpoint, the auxiliary diagnostic tests whether one Windows UTC-to-QPC trend fits all ten Windows timestamps from five paired reads. It intersects all 45 pair constraints using exact integers and rational bounds. The relative rate must lie within inclusive ±200 ppm. The model allows 100 ns per Windows UTC difference, equivalent to ±50 ns per reading, as an explicit diagnostic assumption. It retains the original raw brackets, strict Windows zero-rate verdict, unpadded result and result under the allowance. [Prospective scope decision](https://github.com/M0ooBot/Optimizer/commit/c3e36986)

At exactly 140 ms, 200 ppm amounts to 28 µs. The calculation uses the actual elapsed QPC bracket. The [host measurements](WINDOWS-CLOCK-RATE.md) show why the model is worth testing. Eight of nine calibration windows fit the raw brackets and all nine fit under the separate 100 ns sensitivity. A fit describes the sampled interval and can miss a step inside measurement uncertainty. The [entry hold](ENTRY-CLOCK-HOLD.md) retains its original outcome.

The diagnostic still requires valid order and forward progress, strict guest UTC-to-monotonic agreement and the complete raw cross-host interval within ±1 ms. The offline reader independently recomputes the entire checkpoint from the captured raw record and actual attached-console result. Use the original UTC timestamps, strict native chronology, deadlines and six-second live freshness checks through actual release. A response timestamp even 1 ns in the guest’s future fails the live check. [Cross-host preflight decision](CLOCK-PREFLIGHT.md)

| Role | SHA-256 |
| --- | --- |
| Prospective paired probe | `41dd3f0ba1972dc5de4fb1d7e15b2e5c56686d9551561b46ce1ed5337e0fd146` |
| Exclusive raw stdout capture | `1b52fd222c8ca6f8feb9338172086ee49836f7fd4e05171d4f9197d6624b1c5c` |
| Independent offline reader and its base verifier | `ee2b16b331326fd83bd37fea079d1ad0c4278f2179608b4efd75eb178dd0d61d` · `acdc8e6894786d506699fb74e8edebc937a33b1234a0a69e411e3e6d2bf18936` |
| Probe controls and offline reader controls | `e772ecdc03d060a946e676a13f57c09964a555349a3b62f096ecd52d58050aed` · `6f9758544fa033f7a99ade8ab457d2f886a2e569aa0eddf9ae403ac2cf979d4a` |
| Operating card and native Windows reader executable | `f4a659e8c3e87a321ef501365c4441f20bbeaf604d702aa979a57f9c257a06e5` · `42ac541168e97dedb9aabd8be335539fc41c682e414b9e8d137b164fb68683b0` |

Fifteen synthetic PowerShell checks and three checks of retained observations passed. The independent reader passed 13 synthetic tests. The controls cover the exact rate and allowance boundaries and overruns, a steady rate near 109 ppm, a globally infeasible case with individually admissible adjacent pairs, invalid frequency or ordering, nonadvancing clocks, a detectable step, strict guest elapsed checks and the full raw cross-host interval. These were isolated assessments and raw replays. No new checkpoint, idle session, reservation or native workload was run.
