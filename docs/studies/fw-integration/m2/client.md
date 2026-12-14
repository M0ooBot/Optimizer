# M2 direct reference client

Supply an M0 mission JSON file to opt into M2. The default client still submits one M1 cruise case. Use a Linux or WSL environment with the candidate, its workbook and intent, its catalog, stock AVL, and the pinned VSM build. The B19 M0 mission supplies 12 m/s for cruise and 8 m/s for the low-speed sweep. Other missions supply their own speeds.

```bash
python -m planeopt.fw_successor_client run DESIGN b19 CATALOG \
  --mission docs/studies/fw-integration/m0/plan-b19.json --avl-command /path/to/avl
```

The request checks the mission revision, workbook hash, forward placement, warm atmosphere and expected installed mass and CG against the frozen inputs. When the mission supplies `source_hashes.candidate_manifest`, the request also compares it with the candidate manifest hash. The M0 study manifest and result hashes identify historical evidence. The run preserves these declarations, the exact mission file and the hashes of the actual evaluation inputs.

The client streams provisional geometry, native cruise loads and method status events before the final reply. Finned power-off AVL trim supplies the operating state for NeuralFoil profile drag. The bare neutral VSM diagnostic can run concurrently when affinity permits two numerical workers. The sweep uses its own mission speed and leaves cruise speeds, trim and forces unchanged. An unsupported profile leaves total drag and dependent power open. A VSM support gap, missing low-speed declaration or missing VSM installation leaves the sweep open. Unexpected worker or solver failures abort publication.

Evidence capture is enabled by default. Use `--no-vsm` only for the M2 cruise and profile timing control. `--time-limit` and `--stop-after` preserve completed work after worker cleanup. `--cancel-after` cancels the request. The store saves compact method summaries and independently compressed, hash-checked pages.

```bash
python -m planeopt.fw_successor_client replay DESIGN RUN_ID
python -m planeopt.fw_successor_client replay DESIGN RUN_ID \
  --case warm-forward-expected-cruise-off --curve profile-strips --page 0
python -m planeopt.fw_successor_client replay DESIGN RUN_ID \
  --case bare-neutral-low-speed --curve vsm-lift-curve --field alpha_deg --field cl
```

The cruise case also has `native-strips` and `avl-strip-moments` curves. Replay `vsm-strips` under the low-speed case to obtain panel evidence. Match each row's `sample_id` to the lift-curve sample's `id`. Gap rows preserve the fields available from the adapter. Reading these pages needs no solver.

## Verification

At revision `940c79dc`, the Linux successor suite passed 104 tests in 3 min 29 s with the authenticated B19 inputs, the M1 B19 design and the pinned VSM runtime. The separate regression selection for the legacy screen and server, service, fingerprint, development, scheduling and SAE paths passed 158 tests with one deselected. The stock B19 smoke run exercised the real native AVL, NeuralFoil and VSM adapters. Its offline replay recovered every indexed native, profile and low-speed row.

Service fault tests use an isolated real request supervisor and numerical doubles. They cover a VSM crash while AVL is blocked, malformed or missing output, incompatible parent method bindings, stale mission bytes, unsupported profile drag, a VSM numerical gap, stop-and-save and cancellation. A crash or inconsistent observation fails publication. Clean numerical gaps preserve independent completed evidence. The request binds NeuralFoil model files and runtime and the pinned VSM source and dependencies before dispatch and rechecks them before atomic publication. These tests exercise the M2 reference cases and their evidence handling. Full routine assessment timing and aircraft verification remain open.

After tightening the payload guards, 32 focused tests passed on a fresh Linux copy with the authenticated B19 inputs. They cover truncated VSM panel arrays, missing lift and event values, invalid AVL force and strip moments, inconsistent profile drag and source digests, and the order in which the client observes cruise loads and references. The final guards also accepted the complete adapter payloads reconstructed from the stock B19 smoke run, including all 64 panels in each observed VSM state and the hashes recalculated from saved native files.
