# Isolated AVL equivalence on captured stock direct decks

Prospective protocol for the B19 and B06 nominal first-warm direct captures. The published CANDIDATE remained experimental. Use only its sealed stock direct native evidence to run identical commands through stock D and the previously tested private AVL binary AD. This tests the native numerical change independently of the service, scheduler, publication and reductions. No solver execution is part of this handoff. [Source seals](../SOURCES.md) · [Existing native equivalence](../../equivalence/README.md) · [Recovery scope](../../../../../FW_SOLVER_PUBLIC_RECOVERY.md#sequence-and-restart-rules)

## Fixed screen and expansion

Use `b19-warm-1-d` and `b06-warm-1-d` in that order. From captured case IDs with an AVL start, choose the first case in lexical order independently for `roll.plus`, `roll.minus`, launch and cruise. Exclude signed-roll children from the launch and cruise selections. Selection uses the case IDs and native-start roster, without considering scores, margins, physical signs, convergence or output completeness. Include every captured ordinal and retry for each selected case, in original per-wing start order. The generated manifest identifies all selected roles before any solve. If a selected role or original attempt lacks required evidence, stop and retain the incomplete preparation. Substituting an easier case would change the registration.

After an independently accepted screen, the full fixed-deck pass uses the same two complete start rosters with 275 B19 and 236 B06 AVL attempts. Retain all launches, reaps, failures and retries. The full pass repeats the selected screen decks as part of that denominator and adds every other original AVL attempt, without adjusting commands or order in response to results. A gap in original native bytes or exit evidence blocks the full claim. Budget the full pass before scheduling it. It requires up to 1,022 fresh AVL invocations at one worker and can use separate reviewed scheduling only after the designated scope and evidence rule are fixed.

## Exact evidence and process rules

- Bind each original `result.json` and `scheduler.json` to its sealed audit SHA-256, each case and attempt to the matched scheduler start and reap, and each raw file to the saved content index and SHA-256. Preserve the exact `commands.txt`, the `airplane.avl` lattice and every referenced airfoil companion. Reject unknown or missing deck dependencies. Neither arm may use stage paths, transient settings or outputs from the other arm. Preserve the original captures untouched.
- Bind stock SHA-256 `fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a` and private build 1 SHA-256 `8ed4e54477d2a28cbcbb85b7a07ba660e1f950bdbcff127550a7df54bd7accab`. Check the historical raw build evidence and the nine actual dynamic loader library bindings. Keep the installed stock executable unchanged. Build 2 has a distinct private digest. [Build provenance](../../rebuild/README.md)
- Use a fresh process group, one operating point per process, one math thread per library and CPU 0 inside the standard 0–7 range. The serial process tree has a 12,288 MiB address-space ceiling per inherited process and must pass host admission. Use the existing M9 resource supervisor with an independent observer on CPU 19, or another separately registered CPU outside 0–7. The supervisor requires a flushed initial sample for the exact controller process before releasing it. The controller checks the observer's live process descriptor and the shared reservation during preflight, before dispatch and while running. Each run retains process and start identities, elapsed time, GNU time peak RSS, exit status, immutable input bytes, complete generated files and consolidated AVL output. Alternate D/AD then AD/D for successive saved attempts. Use separate new WSL-native ext4 directories for sealed replay inputs and each native arm, with 2 GiB reserve on guest and backing volumes beyond retained artifacts. Preserve interruption and failure records without retrying a new failed replay within the pair.
- Reproduce the historical `DirectAVLSession` filesystem handshake. Send the captured command bytes once, wait for `done.run`, keep the merged stdout and stderr snapshot at that barrier, then send only the ordinary `quit` epilogue. The registered native deadline is 120 seconds for the point and two seconds for closing, with bounded group cleanup. Exact historical agreement covers totals, body forces, stability derivatives, strip loads, CPOML and the merged diagnostic snapshot, including trim iterations and warnings. Keep and compare complete merged logs and `done.run` between both fresh arms. The capture contains the merged snapshot and does not separately identify stderr or retain the `done.run` bytes. Any snapshot difference, including an unexplained marker-to-log boundary difference, fails exact parity. Both arms must match AVL 3.52, one normalwash factorization and the original return code. Require private peak RSS of at most 105% of stock per pair.

This screen has one comparison per captured ordinal. Its exact native and RSS gates can support expansion. Historical initial and repeated timing thresholds still require their registered repeat protocol. Timing evidence from this fixed-deck pass supplies no service speed result and does not establish a schedule or memory-admission change. A full fixed-deck pass still only exercises captured AVL invocations. It does not reproduce dynamic trim state selection, VSM, Flow5, adaptive worker scheduling, saved-evidence generation or installed MCP/Plane UI receipts. An integrated AD candidate requires separate A integration, full matched direct work and the registered installed-service gates. [M9 qualification rules](../../../../../FW_SOLVER_SPEED_TRIALS.md)

## Operator commands after reservation and review

Run only in the designated WSL environment and in separately coordinated windows. Derive `B19_STOCK_D` and `B06_STOCK_D` from the original nominal operator plans and sealed attempt IDs through approved local access. Supply the resulting official `runs/<id>` directories. Bind the shared acquisition record with `operate.py bind-holder` and the persistent holder TTY. Use owner `C NATIVE SCREEN 01` for the preparation and replay windows and `C NATIVE FULL 01` for separately admitted expansion. Confirm headroom and prepare into a fresh ext4 directory. Release while the assembled manifest is reviewed. The replay command starts the independent process-tree observer and requires confirmed terminal absence of tracked processes before it writes its `observer.json` record. Confirm absence of any remaining native descendants independently and release. Keep raw resource samples, process identities and other originals local. [Shared reservation](../../../../../FW_SOLVER_PUBLIC_RECOVERY.md#safeguard-against-simultaneous-starts) · [Holder tool](../operate.py)

```sh
native=docs/studies/fw-integration/m9/recovery/native
python3 -I -B "$native/capture.py" --mode screen \
  --b19 "$B19_STOCK_D" --b06 "$B06_STOCK_D" --output "$NEW_SCREEN_REFERENCE" \
  --common "$COMMON_GIT_DIR" --holder "$BOUND_HOLDER" --backing-root "$WINDOWS_VHDX_VOLUME"
```

Independently review and record the selected manifest SHA-256 before any AVL start. Export the historical rebuild report as raw Git blob bytes to a fresh local file. Check the holder and storage again after preparing. Confirm process-group and observer cleanup after completion or interruption, then release the shared reservation. Do not hold it during evidence review.

```sh
git.exe show 13a3d8bf:docs/studies/fw-integration/m9/rebuild/rebuild-evidence.json > "$LOCAL_REBUILD_REPORT"
python3 -I -B "$native/run.py" --reference "$NEW_SCREEN_REFERENCE" --manifest-sha256 "$REVIEWED_SCREEN_MANIFEST_SHA" \
  --stock "$PINNED_INSTALLED_STOCK" --private "$PINNED_PRIVATE_BUILD_1" --rebuild-report "$LOCAL_REBUILD_REPORT" \
  --output "$NEW_SCREEN_EVIDENCE" --common "$COMMON_GIT_DIR" --holder "$BOUND_HOLDER" \
  --backing-root "$WINDOWS_VHDX_VOLUME" --observer-cpu "$OBSERVER_CPU" \
  --samples "$NEW_PRIVATE_SAMPLES" --disk-tmp "$PRIVATE_DISK_TMP"
```

Use `capture.py --mode full` in a fresh separately admitted window if the screen passes. Supply the independently reviewed screen report and observer record digests using `run.py --screen-report`, `--screen-sha256` and `--screen-observer-sha256`, the new full reference manifest and a fresh output directory. Retain the screen result even if expansion remains blocked. Run the solver-free guard and matcher tests without the reservation when other work allows.

```sh
python3 -I -B -m unittest discover -s "$native" -p test_native.py -v
```
