# Exact saved B19 index replay

The local replay authenticated all eight completed B19 saved result bodies against the authorized manifest and sealed public audit. Each compressed and decoded SHA-256 and byte length agrees with the manifest. The decoded digest agrees with the saved result identity for the corresponding M9 attempt. The client-returned result and scheduler retain separate digests. The saved result and scheduler digests also agree with the original file inventory. [Portable exchange procedure](https://github.com/M0ooBot/Optimizer/blob/e57503fb58c59ac4016fd079ab927daaf2b14554/docs/studies/fw-integration/m9/timing/SAVED_RESULT_EXCHANGE.md)

Each saved index binds the matching nominated M7 request, preview, plan preimage, declared and resolved mission, runtime model, profile and diagnostics. For each attempt the replay checks all 151 case projections and 147 retained mission record hashes, the independent object inventory, and the original source of the single reused CG-grid observation. It checks per-case native-attempt and selected operating-point locators, then reconciles the total with the sealed AVL work ledger. The captured index supplies the scheduler digest and native object locators. Reading the scheduler event body and rehashing dense objects or native artifacts require their original bodies.

Run in WSL from the M8 checkout. Set `M8_B19_BUNDLE` in the local shell to the authorized bundle directory. The command reads the pinned Git objects and streams one saved index at a time. The CLI emits aggregate summaries after successful authentication and replay.

```sh
taskset -c 20 nice -n 19 env OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  python3 -B docs/studies/fw-integration/m8/timed/saved.py "$M8_B19_BUNDLE"
```

Add `--identity-only` to authenticate the eight saved indexes without the downstream decision and physics checks. The Python API `iter_saved(bundle_dir)` yields the public attempt ID and the authenticated index dictionary in sealed order. Use the parsed index only within the authorized local process. The CLI checks that the bundle is owner-only on local home storage, rejects symlinked members and extra entries, and suppresses intermediate downstream output and path-bearing errors.

The in-memory unit tests cover wrong returned and saved identities, rehashed and ambiguous payloads, a traversal member, altered frozen plans and runtime bindings, changed thin states, invalid reuse, a substituted selected point, and unsafe summary strings. The tests use synthetic fixtures and the public M7 control.

```sh
taskset -c 20 nice -n 19 env OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  python3 -B -m unittest discover -s docs/studies/fw-integration/m8/timed -p test_saved.py
```
