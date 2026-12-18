# Corrected Plane UI source custody

On December 18, 2026, A materialized and independently reopened a disjoint 16-file stock source set under B’s inert-only decision `496a535731a4436f921ac3730bca6527e3362d83`. The source base was `b17339d30bd5c3cfec80cc96c397409a49fe9b51`. The one-line toolbar selector patch came from `d997ac6de683edca79f9d54ded66e204ee4faaf9`, raw patch SHA-256 `369c64d81fee201da0d68341bbbfe5d2232b351e07e60d456d943cbe39bada97`. The assembled source totaled 541,232 bytes. The published successor `9215cb165cf573335560d8a2ea231cbe59403e01` on `codex/fw-m7-ui2` contains one insertion and one deletion in the driver, whose Git blob is `5bfa45a21631f95005bd5da74dba86c253965f76`. The original source, registrations and evidence remain in their historical custody. This assembly grants source custody only. [B’s decision](https://github.com/M0ooBot/Optimizer/commit/496a535731a4436f921ac3730bca6527e3362d83) · [Historical source base](https://github.com/M0ooBot/Optimizer/commit/b17339d30bd5c3cfec80cc96c397409a49fe9b51) · [Exact patch](https://github.com/M0ooBot/Optimizer/commit/d997ac6de683edca79f9d54ded66e204ee4faaf9) · [Published successor](https://github.com/M0ooBot/Optimizer/commit/9215cb165cf573335560d8a2ea231cbe59403e01) · [Synthetic selector result](UI-SELECTOR-RESULT.md)

The materializer’s raw SHA-256 was `81f2458eb54199891871c7dae08203a7dd254838c7442cf739d50c1f4310d9e8`. It authenticated the historical Git blobs, the linked checkout and its index before writing. The linked tree shares the original Git common directory and holder lock. The closure rechecked the exact source roster, distinct file identities, raw bytes and the shared holder’s absence. The protected parent grants FullControl only to the owner, SYSTEM and built-in Administrators. The checkout inherits those same three grants, and the raw receipts are retained separately in protected custody.

| Original foreground result, Dec 18 UTC | Receipt bytes | Raw receipt SHA-256 | Canonical inner record SHA-256 |
| --- | ---: | --- | --- |
| Forecast, exit 0 at `06:29:35.5891366` | 16,462 | `ed92e6d51d2a93b5b0e161b06925bd2d7bb142ba17c8e26868235e6a1d45ca16` | `75ab3645de92fbe76d782e0abc117ed91e887bf890b7bbffec27b34bb590d4ca` |
| Materialize, exit 0 at `06:29:45.8124595` | 18,341 | `6aedac025170dbeead0b6dd6578cf3e335168a7307e1f0d2b203802edd8b1801` | `c784084160d292ea3e29a54bd1f5260d3414d5e4f35c9daeba5ca81fd16982d9` |
| Independent reopen, exit 0 at `06:29:52.4754775` | 18,341 | `6aedac025170dbeead0b6dd6578cf3e335168a7307e1f0d2b203802edd8b1801` | `c784084160d292ea3e29a54bd1f5260d3414d5e4f35c9daeba5ca81fd16982d9` |

## Raw byte roster

`recovery` and `contract` are relative to the public M7 study directory. `tools` is relative to the repository. A single digest or length applies to both working source sets. The driver row shows the original and assembled values in order.

| Public source | Bytes | Original and assembled raw SHA-256 |
| --- | ---: | --- |
| `contract/schema-v1.json` | 28,614 | `f2006e13ab9bb5fc382c8ba0aef848cf772f1c34bfe20a01c6a332ec003b5099` |
| `recovery/.gitattributes` | 26 | `551936472e3e3c1365e47100513f9f65ec9244eac7f264359332c64eae24c226` |
| `recovery/experimental-v2.json` | 16,226 | `1cd826811ed3aaad247ea8280cea0fd8e655d4f95375e0465462fb554c867151` |
| `recovery/focused/calibrate_signed_storage.py` | 14,686 | `d5c2d27fcf7909584f212ea5c4ec4ed7f50b7bcfc02a99e68e24d071ec291446` |
| `recovery/focused/native_check.py` | 39,999 | `5da4addb4d27058778a3e6693e2bb58068a1b31a401cb4689e11bbe1ba1c20cd` |
| `recovery/focused/projection.py` | 13,661 | `882135d6a870eef78c2fac1de675c4f75503cce340264122d6b627b74048649c` |
| `recovery/stock/.gitattributes` | 79 | `c4e34aeb9c660ead5586cf300caee331182d4c820b9eadf1070bab0623a1409b` |
| `recovery/stock/controller.py` | 41,944 | `77b5f6d828de687138a4f37643c4a15aa6ce4f636c7ca0af26e9b27a25ee248c` |
| `recovery/stock/mcp_readback.py` | 40,285 | `27569adb4caa98a6d343da0e02b49989e1fbe8f30caab76f66968b8ef3c31d37` |
| `recovery/stock/observer.py` | 52,790 | `9404b4c4e98d2c1b72006b20deed7df3bd27d7d566a587570bc67c11c2aba067` |
| `recovery/stock/preflight.py` | 61,614 | `82401fc4775f03441bb7371bf11f862b7d92874b572d3d1d7321083965f4d9d4` |
| `recovery/stock/supervisor.py` | 113,823 | `1d04fafa8143deb0faa00919a778ef35027c24389d14b0d034c9dcedd2b8d0e3` |
| `recovery/stock/ui_readback.py` | 56,856 → 56,855 | `a98ae85318a10f52b899374064f064e090afb3cacaf1828f941af39a33484113` → `d3584a49475b8a0dc01abb4e88479ea1b357e3d5c1686426bc8fa7fc0bab60f6` |
| `recovery/stock/verify_tree.py` | 40,517 | `0d75f13402f05d4be1e459e52577ca4a8dabd1bc8a567d56f3581cba6c872ff2` |
| `tools/.gitattributes` | 29 | `24e0a928c312ba2120d7153e9222ea3853d2665f71afd18484cbbe42780ac11d` |
| `tools/fw_m7_workflow.py` | 20,084 | `2b5d932a04ad2dd52a8379366aec8161e0ec90775aea02f100b7c81f21cc27b0` |

The two source sets retain the approved working bytes containing CRLF in three files. Canonical LF still matches the historical Git blobs for `experimental-v2.json` (`a256258136973dd9c47a31b0e2f8eb6443a38c09e96a9609f82deb9b985af233`), `calibrate_signed_storage.py` (`adbb14efc454c2cdbd04b406581d527a94e84266e95290b25af985b074ac81e0`) and `projection.py` (`a7978434bc934209e287619e9ea390a916c3405d5bad7e24221743bfa0209af5`).

The relocated controller has identical bytes and needs the new checkout’s absolute controller binding in the eventual common deployment. Supervisor uses the sibling controller, and the controller verifies that the registered path resolves to its own file. The unchanged MCP reader also depends on the registered sibling Plane UI driver, and the reader suite retains its sibling tree verifier. Guest-side provenance checks, independent runtime and loader discovery, the new deployment seal and four fresh registrations still require separate review and authority. [Deployment binding](../DEPLOYMENT.md) · [Corrected cohort proposal](UI-COHORT-PROPOSAL.md)
