# M7 candidate for independent measurement

**Decision requested from the next studies.** Test the stock direct service independently for supervised development screening in the [published support domain](../contract/CONTRACT-v1.md). Test the paired stock reduction separately for preservation of evidence, decisions and delivery time. Both remain experimental. Legacy remains the default. There is no change to ranking, Pareto selection, full verification or aircraft acceptance.

The public operator procedure is in [FW_ROUTINE_SERVICE.md](../../../../FW_ROUTINE_SERVICE.md). The [B06 parent, child and geometry edit](../workflow/b06/README.md), [B19 direct](../direct/README.md) and [current B19 pair](../workflow/b19/direct-reduced-comparison.json) establish workflow evidence on their own recorded versions. The earlier direct runs predate the final scheduler and reader changes. The exact package below reproduced all three direct plans without launching native work and completed the B19 reduced screen. M9 still needs to measure the exact candidate through the normal client. The development pilot on `8d70dcd1` is separate.

## Immutable deployment

| Component | Identity |
| --- | --- |
| Planning and interface | `af00dada76fa7b86069274c3127081b4c7b7c4c1` and `f8bf5a88701dc2564e90684ebcd1bf7e626f5edd` |
| Optimizer source | `de3bd999c077e7c7dbba3ab9d10bd3a967fa283a` |
| [Installed wheel](planeopt-0.1.0-py3-none-any.whl) SHA-256 | `07b3c5265e29604fbbe16bacc003808d93f1b6120f8dc3fb291c9bff4f85bfb5` |
| Runtime model package SHA-256 | `1bfe21780f626837606f393437315a5c46cfd68c5d70b26fd3d4be2b3668f6ce` |
| Plane UI | [ab64350cd9e9277579e2417f2d2068f5659f8c9e](https://github.com/M0ooBot/Plane-UI/tree/ab64350cd9e9277579e2417f2d2068f5659f8c9e) |
| [Direct schema](../contract/schema-v1.json) SHA-256 | `f2006e13ab9bb5fc382c8ba0aef848cf772f1c34bfe20a01c6a332ec003b5099` |
| [Experimental extension](../contract/experimental-v1.json) SHA-256 | `29aefea3e05ccdc9b0adc31e1c0c65b1aac064c4e19f7d551f3a5159837060e9` |
| Stock AVL 3.52 | `fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a` |
| VSM 2.3.0 source | `4f5203a6d8474d185fffd950db5a25fcb2e95caf696318142b2b8e937e6b441a` at `a2a91cb02c05cef4c0201dfe2a666eba8e941f0f` |
| flow5 worker | `81baaa552947b28ef28917190967eff3c4000c7bddc31f5939ef8ff15765af75` |
| flow5 I/O library | `662e3509f0fd28200a15bf4c09b2316e2b045d63270c9cca72d4d8c23bca3b58` |
| flow5 library | `3d65efa4be4b4830cb6bd8df85d22e4d69a73ef2b7bf1e8d6bba64b5e0e8c5e0` |
| XFoil library | `42904e5b307dfffc5c5f7f3204bf3f5825a91f9995d47ce144eabb08fb5660dc` |

The wheel came from the Git source archive containing `src`, `pyproject.toml`, `README.md` and `LICENSE`, built with `uv build --wheel --offline`. The bundled uv 0.12.17 builder warned about the declared uv-build range below 0.12. Use the preserved wheel for exact identity. A rebuilt wheel requires fresh identity checks. A clean Python 3.12.14 environment loaded the installed package without the repository, tools or historical data. The reference dependency set included NumPy 2.4.6, SciPy 1.18.0, AeroSandbox 4.2.10, NeuralFoil 0.3.3, Numba 0.66.0, llvmlite 0.48.0, pandas 3.0.3 and PyYAML 6.0.3. See the reduced receipt bindings for the profile policy, file digests and diagnostic qualification.

## Configuration decisions

Both arms use `fw-successor-routine-v1` with the same approved stock binary, diagnostic eligibility, full variation and CG grid and `static-v1` priority. Use eight CPU slots, no accelerators, five workers, one math thread per worker and a 12,288 MiB service limit, including 384 MiB coordinator allowance. Recheck the realized bounds, complete plan, host pressure and available storage before each run. Preserve the full result and failed attempts. Set the study client transport timeout to 14,400 s without a mission deadline. The 90 s complete-CG and 300 s final goals still apply.

- **D** is `stock-direct-v1` with configuration fingerprint `e62d6d94ef330a172f78012d244aecdca7413bc2ee2dbf6f29798711d1e3206c`. It is the independent baseline and proposed standalone fallback. It needs its own M8 and M9 evidence before any use beyond experimental development.
- **R** is `stock-reduced-v1` with fingerprint `683753ce83ac707cb756831db9aa2e2c6d5b2512bc5c37fd24bcd5f63dd3fec2`. Explicitly supply `--routine-experiment stock-reduced-v1` on the server or study client and select the same ID in the request. [Preview](../workflow/requests/b19-reduced-preview.json) and [screen](../workflow/requests/b19-reduced-screen.json) exercise both optional policies. It is a separate measurement arm. Treat changes in support or governing cases as review items. Do not transfer eligibility or timing to D or the single switches.
- **F** has no distinct deployment in this stock nomination. The private binary has historical evidence only and lacks an accepted integrated timing and equivalence comparison. Do not represent a private process as a stock arm. A subsequent binary or scheduling change requires a separate identity, repeat checks and updated handoff. The server's promoted priority, six-worker trials, measurement-only sinks and individually enabled prediction or roll policies are outside this nomination.

[Three captured stock previews](stock-previews.tar.gz) have archive SHA-256 `159307ff0d25b3fff3587ab2845522d4a286467517c69591300b6f9d233095a6`. On this host these are the plan fingerprints to match on unchanged inputs.

| Revision | D plan |
| --- | --- |
| B19 | `4207a0c04bf336a9b07c06548d7c0ef45412073abe62295353622e43137346ea` |
| B06 | `31b685aafd41e9a68ad3752a9b8b6a26cae7defdfc1a6179cc7cfd0009f83da4` |
| b06m7 | `37f887e9bf9731fee0c56980b3b59ce090ea767dca8041161c8cdb11a1fa7ec2` |

The B19 R preview and dispatch matched `f5d76390694fafc0df1843c753b29ea242ee0af5311128f21863b7012ea8e925`. For other designs derive a fresh plan and verify it against dispatch. Preserve any diagnostic gap. The conditional flow5 translation continues to exclude B06 and b06m7.

**Rollback.** Remove the optional operator flag, keep the static policy and select D on a fresh request, or omit all routine fields to return to legacy. Use explicit `fw-successor-m1` for the single-case control. Keep each original package for bound child requests. An input, policy, scheduler or package change requires a fresh screen. [Rollback rehearsal](../workflow/b06/faults.md) and [compatibility checks](../workflow/regressions.md).

This is a candidate for public measurement. M8 can check deployment compatibility. No blind run before FREEZE. No timing claim, acceptance or default switch follows from this handoff.
