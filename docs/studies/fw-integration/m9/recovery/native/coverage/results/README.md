# Historical AVL coverage additions

**All 36 registered pairs matched exactly.** Fresh stock D and private build-1 AD matched the sealed historical native files for 16 B19 and 20 B06 attempts. The two fresh arms also matched their complete merged diagnostics, completion barrier and exit status. Each arm ran one operating point in a fresh process. The executable and nine resolved-library digests matched the earlier accepted screen. Tool revision `16a96668163e6889c39b31e7406435174ec3e3ab`. [36 individual results and evidence hashes](results.json) · [Registered method](../README.md)

| Wing | Historical roster | Earlier matches | Added matches | Omitted |
| --- | ---: | ---: | ---: | ---: |
| B19 | 275 | 11 | 16 | 248 |
| B06 | 236 | 9 | 20 | 207 |
| Total | **511** | **20** | **36** | **455** |

The path-free roster records all 511 dispositions under their original public request, physical case, worker-local ordinal, public sequence and anonymous worker and attempt tokens. It includes scheduler start and reap rows, command and deck digests, original exit, native return and raw-only status. All 511 historical starts reaped successfully and returned without retry. Coverage now includes **56 of 511** historical fixed-deck pairs. The 455 omissions include all nominal-pitch signed settings on both wings and all B19 signed settings with a LEVEL or STEADY parent. [Complete 511-row roster](roster.json.gz) · [A's scope decision](https://github.com/M0ooBot/Optimizer/blob/8bc9a81e308db8477116636f97791cff645b18fe/docs/studies/fw-integration/m7/recovery/STATUS.md#decision-on-historical-avl-coverage--2026-12-17-061717-utc)

B06 `warm-high.launch.initial.off` ordinal 31 and `design-high.launch.initial.off` ordinal 42 retained complete raw native files with no derived per-attempt state. Both original attempts returned and both replay pairs matched. Their historical cases remained unresolved outside attached-flow angle or combined command bounds. The six B06 powered LEVEL, FULL and STEADY high-offset signed cases kept their scientific failure at collapsed travel with one successful native probe apiece. The two B06 high-offset OFF signs kept their inverted-travel failures with zero native starts and remain outside the 511. The 33 historical D/R pitch crossings count pitch residual and Body-Y once per physical role. The combined 56-pair sample represents 3 of 16 B19 and 2 of 17 B06 crossing roles, with 28 still outside the sample. [Original B06 dispositions](../../../../timing/b06/LAUNCH_ROLL.md) · [Individual stops, failures and pitch roles](results.json)

| Peak RSS per added AVL process | Stock D, KiB | Private AD, KiB |
| --- | ---: | ---: |
| B19 | 1,217,480–1,217,692 | 1,217,332–1,217,696 |
| B06 | 698,492–698,808 | 698,480–698,736 |

All AD peaks stayed within 105% of matched D. The largest paired increase was 0.0223332%. The preparation reservation ran 07:33:43–07:38:32 UTC on December 17, 2026. Independent manifest review followed after release. The replay reservation ran 07:44:28–08:03:42 UTC. Within it, the 72 serial invocations used CPU 0, one math thread per library and a 12,288 MiB address-space ceiling, with the observer on CPU 19. The sampled tree RSS peaked at 1,223.1796875 MiB. There were 2,255 complete samples out of 2,257, zero unknown-affinity samples, zero samples with claim-adjusted headroom, and a clean close with tracked processes absent. Sampled RSS can miss transients and supplies no admission proof for higher concurrency. [Resource and cleanup receipts](results.json)

The replay qualifies only the added historical fixed-deck comparisons. There is no installed-service timing, speedup, publication or scientific qualification from these pairs. Full corrected direct-v2 D/AD evidence still requires all fresh applicable attempts and retries, unchanged signs and support, diagnostics, stock focused and pitch controls, warm and constrained readback, and independent B concurrence at the installed gates. [Installed qualification gates](https://github.com/M0ooBot/Optimizer/blob/8bc9a81e308db8477116636f97791cff645b18fe/docs/studies/fw-integration/m7/recovery/AD-COVERAGE.md)

## Verification

The public command checks the complete roster against the sealed public progress and pair audits. The local command reproduces both releases byte-for-byte from the compact original manifest, preparation receipts, report, and observer close plus the observer stream's header and final line. It uses the close receipt's retained-stream hash and does not reopen native inputs, outputs, or the full observation stream. Each pair's native map digest covers the canonical filename-to-SHA-256 mapping for all historic input and output files, including companions. [Portable and local verifier](project.py)

```sh
study=docs/studies/fw-integration/m9/recovery/native/coverage/results
python3 -I -B "$study/project.py" --verify-public "$study"
python3 -I -B "$study/project.py" "$LOCAL_COMPLETED_COVERAGE_ROOT" --verify "$study"
```

- Reviewed manifest SHA-256 `b2a3bf9141b504d8283217a0e85f5c4951437ab605b67dcfd96de8d9d99fa538`
- Independent full-roster projection SHA-256 `95b89e16cd61768f2b6339816a15081e67665ff93b4da43f82fb85e0c614e400`
- Original replay report SHA-256 `93a7c69e6cee337e3a31a8db8618775e92bc8544eeb63a733207b625db2d734f`
- Published roster gzip SHA-256 `1742533a39e648b67cb324fc2d6840e928006e23963650932d5ebd2c94bda0f2`
