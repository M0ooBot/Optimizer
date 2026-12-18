# Independent B06 seed evidence readback

Run the offline reader after all five B06 seed arms have exited and in the shared-host window approved for evidence readback. Its inputs are the private run directory and the tiny sealed M9 direct request and preview from local Git. The reader uses Python's standard library and the existing M7 raw AVL parser. It can run independently of the recovery wheel. [Focused run procedure](README.md) [Raw AVL parser](../../../../../../tools/fw_m7_evidence_audit.py)

~~~sh
: "${GIT:?Set GIT to the executable for the linked worktree}"
umask 077
python3 -B docs/studies/fw-integration/m7/recovery/focused/verify_seed_evidence.py \
  "$FOCUSED_RUN" --git "$GIT" > "$FOCUSED_RUN/evidence_verification.json"
~~~

Verify the exit code before using the report. The reader exits with a path-free error code if a binding, object, ledger, reconstructed value or W3 check fails. Preserve the original run and compare the failing item against the local evidence. Set GIT to the executable that reads the linked worktree. In WSL, use the absolute path to git.exe when the Windows executable is outside PATH.

The sealed direct v1 fingerprint anchors the recorded profile and diagnostic deployment. The reader reconstructs each v2 fingerprint from its reviewed policy and checks it against the measurement, per-arm projection and final compact report. It verifies the worker's exact optional policy separately.

The reader verifies that each object descriptor names its exact content-addressed relative path. It checks lengths and bytes, rejects symlinked or escaping paths, reopens all indexed dense cases and native state objects, and checks the remaining content-addressed inventory. It binds decks and lattices to the AVL process event identities, then compares actual starts and reaps with the recorded limits and measurement. It verifies the selected attempt against the final dense state and checks every retained native observation against its source files.

The numerical checks recompute the delivered channel scalar, applied force, thrust moment about actual CG, rotated force and moment, and the pack and channel power for saved operating points. The actual CG comes from the sealed role, and reference checks use both the retained AVL lattice and the raw native totals. The reader follows the released, attempted and gated maximum-power records explicitly. It compares v2 requested thrust across the selected attempt and saved records, applies the existing request tolerance, and checks the v2 delivered scalar exactly against its channel. The reader binds angle of attack and elevator deflection to the raw AVL totals and the selected native attempt. It requires independently reconstructed normal and pitch residuals within 0.003 N and 0.0003 N m before accepting a supported W3 row. It then applies the registered B06 symmetric stops and pitch band. An unresolved overall trim can retain a conditional pitch verdict.

The allowlisted JSON contains the four public roles, their raw object and command digests, selected numerical fields, reconstructed reference and propulsion quantities, W3, and counts. Keep raw evidence and any operator investigation local. The stage covers the B06 launch seed roles. A full-mission check, fresh binary readback, independent power-curve lookup, stage timing and B's qualification use their registered procedures. A retained power operating point establishes its own recorded channel and electrical consistency. An earlier lookup requires an independently captured trace to establish its actual call.

~~~sh
python3 -B -m unittest discover -s docs/studies/fw-integration/m7/recovery/focused \
  -p test_verify_seed_evidence.py -v
~~~
