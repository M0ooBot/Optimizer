# Build the installed B06 trial package

The frozen package source is `2225e31cf6c71c497fc65ce70e922ad631501335`. Its 4,147,200-byte Git tar has SHA-256 `ec858d327284c11379dbf66a1cdfe16c4081f5783e57eb8c9272a011accfa189`. It contains only the package sources, build metadata, dependency lock, README and license. To reproduce the tar from the assigned Windows worktree, use a fresh local output path.

```powershell
$rev = '2225e31cf6c71c497fc65ce70e922ad631501335'
git -c core.autocrlf=true -c tar.umask=0002 archive --format=tar --output=$archive $rev src pyproject.toml uv.lock README.md LICENSE
Get-FileHash -Algorithm SHA256 -LiteralPath $archive
```

Copy the sealed tar to the reviewed private ext4 location and call [the build operator](build_wheel.py) under A's live operation guard. Set `BUILD_OPERATOR` to the absolute operator path, `ARCHIVE` to the sealed tar, `BUILD_OUT` to a fresh ext4 directory, `REFERENCE` to the reviewed historical recovery venv's parent and `BASE_PYTHON` to the exact CPython 3.12.14 executable. Use the cached uv 0.12.17 executable and cache plus the original stock native paths. Set `CPUQuota=100%` in the transient service and pass `--cpu-quota 1` to the guard. Keep the existing affinity mask 0–7, exclusive holder, inspected host capacity and closure checks. [Operation guard](README.md) · [Original recovery build and pins](../../build/README.md)

```bash
ARGV=(/usr/bin/python3 -I -B "$BUILD_OPERATOR"
  --archive "$ARCHIVE" --commit 2225e31cf6c71c497fc65ce70e922ad631501335
  --archive-sha256 ec858d327284c11379dbf66a1cdfe16c4081f5783e57eb8c9272a011accfa189
  --output "$BUILD_OUT" --uv "$UV_EXE" --uv-cache "$UV_CACHE" --python "$BASE_PYTHON"
  --reference-site "$REFERENCE/venv/lib/python3.12/site-packages"
  --vsm-requirements "$REFERENCE/requirements-vsm.txt" --avl "$STOCK_AVL"
  --flow5 "$FLOW5_WORKER" --flow5-lib "$FLOW5_IO" --flow5-lib "$FLOW5_LIBRARY" --flow5-lib "$XFOIL_LIBRARY")
```

The operator builds twice offline with one concurrent uv job and one numerical thread. It checks actual CPU bandwidth, archive and interpreter hashes, reproducible wheel bytes, all wheel RECORD entries, archived source bytes, license, README and console commands. It installs into a fresh venv using only the frozen hashed core and MCP dependencies and the reviewed VSM supplement and RECORD. It checks installed source files, installed import origins, stock model bindings, native file pins and the two CLI entry points without solving. Require the original guarded wait and independent closure before accepting `build.json`. Keep the original report and logs private and publish only their sanitized metadata. Verify live loader resolution and complete installed previews before dispatch.
