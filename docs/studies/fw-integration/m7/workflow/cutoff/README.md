# B06 stop at the requested deadline

The [client capture](client.tar.gz) contains both real MCP exchanges with request, response, event stream and client receipt. The [portable run](archive/manifest.json) contains the original result and its pinned reader wheel. The [readback](reader-cutoff.md) checks the independent Plane UI bridge and saved-reader arrays. All observations use public development inputs.

| Observation | Result |
| --- | --- |
| Source and wheel | Optimizer `ee043e14f6efc4f5504986cc68c79e04c6f133ea`, wheel SHA-256 `458f37c5525ca7eff6cc30cbbc2992a223354f249859e78d10b17617886d00ce` |
| Prior preview | `direct-ee043e14/preview-b06/`, standard public 8-CPU request without a deadline |
| Screen | `cutoff01/`, fresh isolated copy of the same B06 revision, explicit 90 s limit |
| Shared plan fingerprint | `31b685aafd41e9a68ad3752a9b8b6a26cae7defdfc1a6179cc7cfd0009f83da4` |
| First geometry, aerodynamic, provisional CG, launch | 0.588, 16.482, 30.907, 33.216 s from submission to client observation |
| Receipt | Partial at 89.064 s, with 0.932 s separate server startup. The committed event arrived at 88.869 s. |
| Work | 252 events, 34 native starts, 34 reaps and 29 returned operating points. Five were interrupted. No surviving AVL process. |
| Evidence | 159 logical entries including geometry and diagnostics. 11 direct, 18 excluded, one unresolved and 129 unfinished. The powered and power-off forward cases both retained 284 strips. |
| Limits | Neither complete CG nor the full mission was observed. The cutoff is an explicit fault check and has no speed qualification. |

The pre-cutoff preview and the screen have different work directories and deadline options. Their configuration, bindings and plan preimage agree. Recompute the SHA-256 of `plan_fingerprint_input` in each response with Python's sorted-key JSON, default separators, UTF-8 encoding and nonfinite values rejected. The original screen had 11 null success reason codes where the v1 schema calls for omission. All 252 events conformed. Reader `8d70dcd1dae579ee0488bf99043e5a02e33ca01b` removes the optional nulls on read and exposes both excluded flow5 entries. The immutable stored bytes are preserved. Archive and receipt paths contain the original operator's installation and run locations.

Extract `client.tar.gz` in a fresh directory. Its SHA-256 is `e891253550b8bda27745e52ea6f2718bb078a0dd831203e01edd184d6f50eedd`. The screen event stream SHA-256 is `152c2727dc12816c90b21fcca9262578469058c2dce2d1b04bbe9a67206f31f7`. Receipt hashes cover the exact request and response bytes.

From this directory, with Python 3.12 and the installed reader dependencies, use a nonexistent destination for restore.

```sh
python archive/archive-tool.py verify archive
python archive/archive-tool.py restore archive /path/to/fresh-replay
python archive/archive-tool.py replay archive /path/to/fresh-replay --python /path/to/python
```

The restored result SHA-256 is `23b8abf8905344fa49a2738f68632866df7560e4cb342273bca4b98a031200f4`. The replay checked geometry, the forward power-off operating point, strip data and raw commands without launching a solver.
