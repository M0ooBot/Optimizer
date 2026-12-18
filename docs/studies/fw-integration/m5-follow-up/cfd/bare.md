# Bare B19 replay against the archived OpenFOAM grids

Both fresh AVL 3.52 captures reproduced all five archived native outputs byte for byte. The uncut bare B19 condition was 4° alpha, neutral controls, zero sideslip, power off and 9.6494354162 m/s. Both captures retained 308 strips, both bare wing surfaces and complete CPOML. Each used one operating point and one factorization with zero retries. The replay recovered the same 1.8775952 N of integrated lift, the same native diagnostics, and the following differences from the two OpenFOAM grids.

| Archived OpenFOAM grid | AVL minus CFD lift (N) | AVL minus CFD ±50 mm share (pp) | AVL minus CFD ±150 mm share (pp) |
| --- | ---: | ---: | ---: |
| 438,042 cells | −0.257552 | +1.82481 | +3.25992 |
| 719,232 cells | −0.457861 | +1.35991 | +3.10009 |

Force in the common span bins and the uncovered end-bin force also reproduced the M4 comparison exactly in both arms. The result carries forward the matched bare-point evidence with the measured private VELSUM binary. The grid sensitivity, absolute lift discrepancy and missing compatible finned, deflected and dynamic validation remain open. [Frozen pair protocol](bare-protocol.md) · [M4 review](../../m4/cfd/README.md) · [Shared CFD findings register](../../m6/cfd/LEDGER.md)

The WSL CPU 16 runs took 13.590 s stock and 7.085 s private. Peak RSS was 815,540 and 815,520 KiB, respectively. This compatibility pair ran after campaign timing and used zero OpenFOAM and lifting-line calls.

## Verify the captured evidence

The [portable archive](bare-evidence.tar.gz) has SHA-256 `c918e084d8d1b3d28c976f04f69b5cf138b110bd4e59d413c8a54aab6f22925a`. It retains both native decks, contours, outputs, logs, resource records, host snapshots and comparison results. Executable paths in the GNU time command lines use portable names. The original timing file hashes are retained alongside the portable checksums.

Extract the [pinned M4 reference](../../m4/cfd/avl-bare4.tar.gz) and the portable evidence into separate empty directories. Run from the repository root with the local Issue 28 Git revision available. Set `FW_CFD_GIT=git.exe` in WSL when reading Git objects from the Windows checkout.

```sh
(cd "$CAPTURE" && sha256sum -c --quiet manifest.sha256)
PYTHONPATH=src:. python -m tools.fw_m5_bare_crosscheck replay "$M4_REFERENCE" "$CAPTURE"
```

To repeat the two fresh captures, use the pinned private executable and installed stock, and pass a new output directory.

```sh
PYTHONPATH=src:. python -m tools.fw_m5_bare_crosscheck run "$M4_REFERENCE" "$NEW_CAPTURE" "$PRIVATE_AVL"
```
