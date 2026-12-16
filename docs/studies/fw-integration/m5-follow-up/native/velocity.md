# Fresh B19 velocity summation

The private build changes VELSUM in AVL 3.52. It traverses the control-point and vortex coefficient matrices in 64-target tiles and uses each loaded coefficient for all circulation channels. The source vortex order stays ascending in every scalar sum. Both arms use stock body-source, total velocity and load calculations. Each sample uses a new process, one operating point, one normalwash AIC factorization, and no retry.

The [frozen protocol](protocol.md) uses the archived B19 trim repeat and signed roll cases with the 12-chordwise-panel lattice, 380 strips and complete CPOML capture. Every accepted sample must match the archived stock totals, wind and body derivatives, raw strip load and moment data, and CPOML byte for byte. The replay verifies archived input and output identities against the M2 manifest, and checks the native warnings, chronological order, affinity, status and RSS.

## Isolated result

All 24 samples passed the numerical and diagnostic gates. The private build reduced elapsed time by 54.50% at the median across nine repeat pairs. All state medians passed the 5% minimum, no pair regressed, and every peak RSS stayed within 0.02% of paired stock. The result qualifies the measured binary for a separate full B19 timing arm. The table measures native process time, including output capture.

| State | Initial stock / private (s) | Repeat 1 stock / private (s) | Repeat 2 stock / private (s) | Repeat 3 stock / private (s) | Median repeat reduction |
| --- | ---: | ---: | ---: | ---: | ---: |
| trim-repeat | 37.283 / 14.227 | 40.567 / 14.606 | 40.182 / 15.335 | 39.510 / 14.449 | 63.43% |
| roll-positive | 28.473 / 13.485 | 29.396 / 13.722 | 29.903 / 13.639 | 29.983 / 13.698 | 54.31% |
| roll-negative | 28.596 / 13.665 | 29.242 / 13.305 | 30.090 / 13.586 | 29.489 / 13.667 | 54.50% |

| Gate | Frozen criterion | Observed | Decision |
| --- | --- | --- | --- |
| Fresh process and captured evidence | One factorization and byte parity for every sample | 24 of 24 passed | Advance |
| Median repeat reduction | At least 10% overall and 5% per state | 54.50% overall and at least 54.31% per state | Advance |
| Worst paired reduction | Greater than −5% | 52.21% | Advance |
| Largest candidate RSS change | At most +5% | +0.0135% | Advance |

The run used WSL2 on an Intel Core Ultra 9 285, with CPU 16 and one thread per math library, on 16 December 2026 from 03:14 to 03:23 UTC. The host snapshots show concurrent Python development activity. No OpenFOAM process appeared in the snapshots. GNU time peak RSS ranged from 1,217,580 to 1,217,804 KiB. The installed stock executable retained its pinned hash after the trial.

The [portable native evidence](velocity-evidence.tar.gz) has SHA-256 `b66a7d4c110a3bc1ec9188969444cce4b11a6f225096aa31d2455ca535b5b33e`. The isolated report inside it has SHA-256 `06c7aa273614bf1fe7dc7b268ab211d1da8f0e982b949e76dd4e6ae008dfa8b2`. Independent extraction and replay passed.

## Build and reproduce

The only recompiled object was asetup.o. The new object replaces the original in the same link position. GNU Fortran 16.0.1 used the original -O, -fomit-frame-pointer, -fdefault-real-8 and -fallow-argument-mismatch flags. The source archive, compiler and link arguments, library identities, link input hashes, modified source and unified diff are in the portable archive. Stock AVL SHA-256 is `fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a`. The measured private build is `d447a86d1cfeda671a76523477fd2034b241d58393d36061deacf54ff455ebba`.

An independent rebuild in a second private directory with an equal-length source path differs from the measured binary in four embedded source-path bytes and the twenty-byte GNU build ID. Zeroing the source string and build ID produces identical ELF files with SHA-256 `e399d46777a3ceb52c26632b943c581b18d61ede7685391c882ae080c3647eea`. A rebuild at a longer path can also shift references to constants. Bind a full request to the measured binary digest.

Use the original build directory with its avl.log and source tarball. Extract the [M2 raw fixture and build kit](../../m2/avl-evidence.tar.gz) separately. That kit includes the original AVL 3.52 source by Mark Drela and Harold Youngren under GPL version 2 and the original notices.

```sh
PYTHONPATH=src:. python -m tools.fw_m5_velocity run "$STOCK_BUILD" "$M2_EXTRACTED/stock" "$NEW_RUN"
PYTHONPATH=src:. python -m tools.fw_m5_velocity_archive "$NEW_RUN" --pack "$PORTABLE_ARCHIVE"
```

Verification requires the checked-in M2 raw manifest and an empty directory for unpacking. It reads the captured native files and never starts a solver. The archive stores byte-identical files as hard links. It substitutes portable paths in the compile and timing records, strips load addresses from the shared-library listing, and retains original and portable hashes. The private binary and object are built from the recorded inputs.

```sh
tar -xzf "$PORTABLE_ARCHIVE" -C "$UNPACKED"
PYTHONPATH=src:. python -m tools.fw_m5_velocity_archive "$UNPACKED" --verify
```
