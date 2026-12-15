# Separate native experiment · 15 December 2026

## Cost attribution

Before changing AVL, repeat the [M2 corrected diagnostic](../../m2/avl.md#native-attribution) on the archived B19 trim-repeat, positive and negative roll decks with all 12 chordwise panels and CPOML capture on. Use the original airfoil inputs, lattice and commands from the [M2 archive](../../m2/avl-evidence.tar.gz) stock directory. Run one process per state, one thread on WSL CPU 16 with no retry. Keep these measurements separate from client request times. Collect native start, elapsed time and peak RSS with GNU time, individual stage counts and elapsed times with the M2 wrappers. Report activity on the host.

Require the corrected profiler identity from profile-corrected/build.json in the M2 archive and byte parity with stock on totals, stability, body, strips and CPOML. Preserve every discrepancy. Report component shares per state and inferred cost exposure, without extrapolating a campaign speedup.

## Bounded change and gate

Test isolated thickness pivot storage in a private diagnostic copy of AVL 3.52. Hold compiler, build options, remaining source, paneling, commands and outputs fixed. Keep the installed binary and the scheduler unchanged. Establish fresh-process parity first. Compare repeated and reordered states against independent fresh stock, including a changed three-coordinate reference, signed controls, CPOML and trim. Use the [M3 reuse limits](../../m3/direct-protocol.md) and verify full retained evidence including strip, derivative and support data. Prohibit reuse if any result, identity, coverage, warning or verdict falls outside its acceptance rule. Save the first failure and isolate its cause before any new experiment.

A pivot fix alone avoids no work in a fresh process. Only consider a separate factorization-reuse experiment after physical and evidence parity. Any proposed integrated acceleration needs a complete paired request under the [M5 measurement rules](../../../../FW_SOLVER_IMPLEMENTATION.md#2-measurement-and-advancement-rules). No timing result here qualifies a modified build or stock process reuse for routine operation.
