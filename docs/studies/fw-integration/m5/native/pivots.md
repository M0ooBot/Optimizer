# Isolating AVL thickness pivots

The private AVL 3.52 build reproduced fresh stock throughout the isolated B19 test. Every fresh and retained primary case matched byte for byte in total forces, derivatives, strip body forces, STRP and CPOML. Unmodified stock reproduced the known reuse fault after the first CPOML capture in every retained sequence. Continue to use fresh stock per operating point for the M5 campaign. This experiment qualifies the isolated diagnostic change for further study under the [native protocol](protocol.md). It supplies no routine solver adoption evidence.

## Change and test conditions

The stock CPTHK routine factors each sectional thickness matrix into the shared AVL pivot array. A subsequent circulation solve can then use the saved aerodynamic matrix with the thickness pivots. The private build declares a separate integer pivot array of length NCMAX inside CPTHK and uses it for the thickness factor and solve only. The [M3 finding](../../m3/direct.md) identified the shared-array overwrite. The archived patch, toolchain commands, build log, link input hashes and executable identities record the tested change. Only aoml.o was rebuilt with the original compiler and numerical flags. The installed executable retained SHA-256 fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a. The private executable SHA-256 was 6a37d0e459ca08fc12499de0960ff08f825468007889f3ee0da0153899adfbb4.

All cases use the archived B19 12-chordwise-panel, 380-strip lattice at 12 m/s and 1.1828451563007547 kg/m³, with CPOML after every operating point. The displaced lattice changes the original XYZ reference by +18, +7 and −12 mm. Fresh controls at both references cover constrained trim, the same fixed zero-rate commands, and ±4° aileron commands with −2° elevator. The displaced signed cases additionally command ±0.07 body-axis pb/2V with the matching sign. Forward and reverse retained orders repeat trims and signed commands in one process. A fifth retained order moves the reference from base to displaced, executes both signed states, and returns to base in that same AVL process. The recorded body rates are checked independently of fresh-versus-private parity.

The first independent displaced-rate run used AVL's pitch-rate menu command. Its matched signed-control and pitch-rate evidence remains under the archive's pitch-rate control directory. During reference-transfer setup, signed rate injection also reached a fixed-command row. The archive retains those mixed-rate runs as excluded. The final zero-rate transfer and transition were rerun using explicit zero rates at the two fixed-command positions.

## Native results

| Comparison against fresh stock | Process starts per arm | Native states per arm | Stock parity failures | Private parity failures |
| --- | ---: | ---: | ---: | ---: |
| Independent fresh processes | 8 | 8 | 0 | 0 |
| Base reference, forward and reverse | 2 | 10 | 8 | 0 |
| Displaced reference, forward and reverse | 2 | 10 | 8 | 0 |
| Base → displaced → base | 1 | 5 | 4 | 0 |
| **Total primary matrix** | **13** | **33** | **20** | **0** |

Each primary process exited normally, reported one normalwash AIC factorization, and ran without a retry. Every signed case retained its own output. The first divergent stock observation in the base forward sequence is positive roll after trim. The pitch moment shifts by 0.000187 N·m, the integrated strip pitch moment by 0.000188 N·m, the pitch-rate lift derivative by 0.000804 and Trefftz drag by 0.0000154 N. Strip load coefficients and surface pressures also exceed the replay gates. The private counterpart and every subsequent private state retained exact captured values, native CDCL warning counts and floating-point notes. The results directly link the stock divergence to thickness-pivot contamination in this tested scope.

For fresh zero-rate transfer, force was identical at both reference points. Translating the body moment by the recorded XYZ displacement leaves a maximum error of 1.67 × 10⁻¹⁶ N·m against the newly solved body totals. Independent integration from FSB and high-precision STRP geometry leaves 4.47 × 10⁻⁷ N·m. Both satisfy the [M3 reuse limits](../../m3/direct-protocol.md). The replay also checks force and strip closure, exact reference and strip identities, all stability derivatives, native warnings, the constrained trim targets and full CPOML surface capture. This isolated test exercises attached-flow AVL evidence. It does not evaluate installed profile drag, power or mission classifications.

| Five-state retained process | Stock wall s | Private wall s |
| --- | ---: | ---: |
| Base forward | 96.60 | 98.17 |
| Base reverse | 95.33 | 97.47 |
| Displaced forward | 109.08 | 103.99 |
| Displaced reverse | 108.27 | 107.62 |
| Reference transition | 90.25 | 90.55 |

Native samples include startup and artifact writing. Runs took place on WSL CPUs 12–19, with one math thread, on 15 December 2026 from 18:31 to 18:41 UTC. Independent runs overlapped each other and Python activity from the wider M5 study. No OpenFOAM solver appeared in the sampled processes. GNU time peak RSS across captured processes ranged from 1,217,592 to 1,217,924 KiB. These samples establish parity, with no isolated timing gain attributed to the pivot change.

## Reproduce or replay

Use the frozen stock build directory with its original avl.log and source tarball. Extract the M2 archive separately and point FIXTURES to its stock directory. A new run creates its own private executable and captures only native outputs from that executable or verified stock. The reference-transition command reuses the private build that the fresh and retained tests verified.

    python -m tools.fw_m5_avl_pivots "$STOCK_BUILD" "$FIXTURES" "$EVIDENCE" --cpus 12 13 14 15 16 17
    python -m tools.fw_m5_avl_pivots "$STOCK_BUILD" "$FIXTURES" "$EVIDENCE" --cpus 12 13 14 15 --transfer-only
    python -m tools.fw_m5_pivot_replay "$EVIDENCE" --pack pivot-evidence.tar.gz

The [raw archive](pivot-evidence.tar.gz) has SHA-256 d7362fe3d2a0d5b35d8a67c52c9325a2c163a75c576351b0f41f627890706c22 and contains the input lattice and contours, exact command transcripts, original diagnostic controls, native captures, timing, host process snapshots and per-file hashes. Byte-identical files are represented as archive hard links. The private build binary and object are reproduced from the archived patch and compiler commands. To verify independently without executing AVL, unpack the archive to an empty directory and run the replay verifier there.

    tar -xzf pivot-evidence.tar.gz -C "$UNPACKED"
    python -m tools.fw_m5_pivot_replay "$UNPACKED" --verify
