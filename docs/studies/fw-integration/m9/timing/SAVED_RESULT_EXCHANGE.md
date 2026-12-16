# Exact saved-result exchange

The [B19 portable handoff](b19/handoff/manifest.json) indexes the sealed saved-result, scheduler and separate client-response hashes for all eight attempts. It contains the two exact screen requests and two exact previews. The requests retain the mission declarations and the previews retain the plan fingerprints and realized work. Each full saved result contains the resolved mission as well.

The eight saved-result hashes differ from the eight client-response hashes. The completed Linux B19 capture contains the client responses. The official saved originals are on the approved public design volume. The saved projection preserves nested absolute executable paths, so keep the byte-exact saved JSON and its gzip copies in the private exchange directory. Gzip does not remove those paths. Share the private bundle with the intended reviewers through approved local access. The handoff for Git contains only the verified requests, previews and path-free manifest. The automated path and credential scan is an additional safeguard for these reviewed inputs. It does not establish that arbitrary JSON is safe to publish.

## Produce the bundles

Use the campaign key `b19`, `b06` or `constrained`. The sealed audit must cover the whole registered campaign. That means eight completed attempts for either nominal wing and two for the separate constrained B19 control. Keep the audit, capture index and operator plan unchanged. The portable handoff reads only the sealed Linux capture. Full saved extraction requires the two approved owning design directories and a separately authorized quiet read window.

```sh
study=docs/studies/fw-integration/m9/timing
run_root="$HOME/fw-m9-candidate"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 BLIS_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export TMPDIR="$HOME/fw-m9-pilot/tmp"

taskset -c 19 nice -n 19 python3 -I -B "$study/saved_result_exchange.py" handoff \
  --audit "$SEALED_AUDIT" --audit-sha256 "$AUDIT_SHA256" --capture "$SEALED_CAPTURE" \
  --output "$study/$KEY/handoff"

mkdir -p "$run_root/share"
taskset -c 19 nice -n 19 python3 -I -B "$study/saved_result_exchange.py" private-saved \
  --audit "$SEALED_AUDIT" --audit-sha256 "$AUDIT_SHA256" --capture "$SEALED_CAPTURE" \
  --d-design "$D_DESIGN" --r-design "$R_DESIGN" --output "$run_root/share/$KEY"
```

Supply each owning design folder at the level containing `runs`. The extractor uses the sealed run ID to select only its `runs/<id>/result.json`. It verifies the exact saved SHA-256 against the audit and original attempt before compression. It leaves the source bytes intact and creates a fresh directory with a manifest written last. The private destination must be outside Git worktrees.

Gzip uses a fixed compression level, a zero timestamp and an empty original filename. The manifest records both the exact original SHA-256 and the gzip SHA-256. For reproducible gzip bytes, use the same Python and zlib implementation. Verification rejects extra bundle entries and checks the uncompressed bytes against the sealed audit.

## Verify before handing off

```sh
taskset -c 19 nice -n 19 python3 -I -B "$study/saved_result_exchange.py" verify \
  --audit "$SEALED_AUDIT" --audit-sha256 "$AUDIT_SHA256" \
  --bundle "$BUNDLE" --manifest-sha256 "$MANIFEST_SHA256"
```

For B19, the sealed audit SHA-256 is `159ef1981e7ae5e9aa2c26c9789ca75b88a75fe20183199ea77b0701d38bd2ce`. The verified portable B19 manifest SHA-256 is `173ea51db2d1c092e51a1ca10dc181ec14a3612b66a90a7eb1f768a3551b0a6d`. Give reviewers the exact audited JSON bytes and the independently retained bundle manifest digest. If retrieving the audit from Git, use the raw blob bytes so checkout line endings do not affect its hash. This exchange packages saved indexes and preview inputs. Native objects and resource streams stay with the original campaign evidence.

The focused tests use synthetic captures and temporary storage.

```sh
python3 -I -B -m unittest discover -s "$study" -p 'test_saved_result_exchange.py' -v
```
