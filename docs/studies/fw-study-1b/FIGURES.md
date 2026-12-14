# Study 1B figures | Can the models pick the better wing?

14 December 2026. The tunnel comparison asks whether the predicted change agrees with measurement. The B19 figures ask whether changing one part of a model gives a repeatable numerical result. Those tests answer different questions.

[Study report](https://github.com/M0ooBot/Optimizer/tree/codex/fw-study-1b/docs/studies/fw-study-1b) · [Reproduction tools](https://github.com/M0ooBot/Optimizer/tree/codex/fw-study-1b/tools/fw_study_1b) · [Measurement sources](https://github.com/M0ooBot/Optimizer/blob/codex/fw-study-1b/docs/studies/fw-study-1b/VALIDATION.md)

## 01 · Does taper change lift in the predicted direction?

![Predicted versus measured lift change for four S8036 tapered wings relative to a rectangular wing, in lifting line, AVL and VSM](measurements/summary/s8036-paired-directions.png)

Each point compares a tapered wing with a rectangular wing at the same corrected angle. Right means the tapered wing produced more lift in the tunnel. Up means the model predicted more lift. The diagonal is exact agreement. Grey bands mark changes within 0.02 lift coefficient on either axis. Many measured changes produced little predicted response. Reconstructing chord from the printed aspect ratio left the directional conclusions unchanged. All points come from one experimental family.

[Tunnel study, Fig. 7](https://www.emiliobotero.com/publications/low_re_taper.pdf#page=8) · [Point data](https://github.com/M0ooBot/Optimizer/blob/codex/fw-study-1b/docs/studies/fw-study-1b/measurements/summary/s8036-pair-directions.csv) · [Geometry audit](https://github.com/M0ooBot/Optimizer/blob/codex/fw-study-1b/docs/studies/fw-study-1b/GEOMETRY.md)
