# Stock CANDIDATE preflight

Prepare one campaign at a time for the [exact M7 CANDIDATE](https://github.com/M0ooBot/Optimizer/blob/3f273682a0148bfa5d7cb1e445b33dde3f928593/docs/studies/fw-integration/m7/candidate/README.md). Both arms use the pinned installed wheel, stock AVL and the static scheduler. D requests `stock-direct-v1`. R requests `stock-reduced-v1` with exactly that server experiment enabled. Keep all public design and catalog stages disjoint on the approved D: 9p volume. Keep the venv, deployment artifacts, plans, capture, and scratch on private Linux storage.

| Campaign | Order | Worker policy |
| --- | --- | --- |
| B19 nominal | D R, R D, D R, R D | CPUs 0–7, eight slots, five workers |
| B06 nominal | R D, D R, R D, D R | CPUs 0–7, eight slots, five workers |
| B19 constrained | D R, cold only | CPUs 14–17, two slots, two workers |

All three campaigns use the realized 12,288 MiB admission ceiling, including 384 MiB for the coordinator, and one math thread per worker. The published deployment supplies a CPU limit and derives memory admission from host availability. The 4,096 MiB M6 limit is unsupported here. The constrained campaign measures a CPU-only control and stays outside timing comparisons. Keep the reviewed 14,400 s transport timeout and omit a mission deadline.

## Prepare the requests and bind the captured previews

Use `nominal` for either public revision or `constrained` for B19 alone. The command creates four private files. Capture each generated preview request on its own staged arm through the exact installed M7 client and retain the original `request.json`, `response.json`, `events.jsonl` and `receipt.json` in its capture directory. Use the selected affinity and the D/R operator configuration above. The builder uses the separate ordinary screen requests for the planned submissions. Fresh preview acquisition and screen execution are separate operator actions.

```sh
m9=docs/studies/fw-integration/m9
GIT='/mnt/c/Program Files/Git/cmd/git.exe'
"$SERVER_PYTHON" -I -B "$m9/candidate/preflight.py" requests "$WORKLOAD" \
  --purpose "$PURPOSE" --output "$REQUESTS" --git "$GIT"
```

The nominal D requests and B19 R request preserve the exact public bytes. The generated B06 R request changes the configuration alone. The constrained requests also bind `cpu_limit` to two on both arms. The matching preview adds `preview: true` without changing the declaration.

```sh
"$SERVER_PYTHON" -I -B "$m9/candidate/preflight.py" plan "$WORKLOAD" --purpose "$PURPOSE" \
  --requests "$REQUESTS" --d-preview "$D_PREVIEW" --r-preview "$R_PREVIEW" \
  --d-designs "$D_DESIGNS" --d-catalog "$D_CATALOG" --r-designs "$R_DESIGNS" --r-catalog "$R_CATALOG" \
  --server-python "$SERVER_PYTHON" --dependency-paths "$DEPENDENCY_PTH" --wheel "$CANDIDATE_WHEEL" \
  --stock-avl "$STOCK_AVL" --flow5-worker "$FLOW5_WORKER" \
  --flow5-lib "$FLOW5_IO_LIB" --flow5-lib "$FLOW5_LIB" --flow5-lib "$XFOIL_LIB" \
  --output "$NEW_PLAN" --git "$GIT"
```

`--d-designs` and `--r-designs` identify the parent `designs` folders, with the public `flying-wing-1` design beneath each. Supply the reviewed dependency `.pth` file and the three named library paths used by M7. The plan prints the independent-review digest. It binds both screen requests, all eight preview artifacts, the input hashes and deployment files. It preserves the base physical inputs while allowing the registered reductions to change operations, dependency edges and work. B19 keeps both eligible Flow5 comparisons and VSM. B06 keeps VSM and both published Flow5 contour exclusions.

## Verify before dispatch

```sh
"$SERVER_PYTHON" -I -B "$m9/candidate/preflight.py" verify "$NEW_PLAN" \
  --expected-plan-sha256 "$REVIEWED_PLAN_SHA256" --verify-deployment
```

Retain the path-free verification output alongside the privately reviewed plan. This check verifies exact installed wheel bytes, the literal dependency paths, stock/Flow5 binaries and libraries, model/profile/VSM identity and both actual staged input maps. The isolated subprocess uses the installed candidate's input reader and planner to recompute both entire previews. It neither launches a service nor invokes a solver. Recompute the B06 R and both constrained previews because CANDIDATE supplies no published captured preview for those three combinations. Both nominal D fingerprints and the nominal B19 R fingerprint also match the pinned public evidence directly. Keep the full preview artifacts for the [transport](../transport/CANDIDATE.md) to compare against dispatch.

The seven offline tests use exact Git archive and wheel objects, archived public D and R previews, synthetic re-envelopes for unpublished variants, and an inert installed-probe mock. Run `python -B -m unittest discover -s docs/studies/fw-integration/m9/candidate -p 'test_*.py'`. On a Windows-linked checkout from WSL, set `FW_M9_TEST_GIT` to the Windows Git executable. The suite supplies zero eligible timing pairs.
