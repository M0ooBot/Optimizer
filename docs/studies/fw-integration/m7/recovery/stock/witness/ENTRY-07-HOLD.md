# A07 held during guest entry

On December 18, 2026, A opened the A07 reservation at `03:59:11.475260Z`. The original entry capacity helper returned zero, and the Windows start sealer settled. The guest entry caller forwarded the actual approved authority join and reached its child live-request sealer. That child stopped at line 66 with `NameError`. Its authority check called bare `sha256`, while the module imported `hashlib` without binding that name. The child failed before its request or input FIFO creation. The parent had already retained the boot-entry, idle-session and entry-boundary records. [A07 admission scope](ADMISSION-07.md)

| Original event | UTC |
| --- | --- |
| Entry capacity PS5 helper OS exit, code 0 | 03:59:45.6381872 |
| Entry capacity PS7 console OS exit, code 0 | 03:59:57.2319934 |
| Capacity console wait observed | 03:59:57.2441276 |
| Enclosing capacity caller returned 0 observed | 03:59:57.5100414 |
| Windows start sealer returned 0 observed, approved binding `83a084fc` | 04:00:03.9802685 |
| Guest entry caller returned 1 observed, approved binding `73f5dfad` | 04:00:09.9382752 |

A stopped entry under disposition `0ac2075d`. No watcher, waiting bootstrap, native submission or reader ran. A verified targeted Windows and Linux absence at `04:00:36.2403994Z` and `04:00:36.6343911Z` while retaining the original holder. A observed the original holder return zero and release at `04:00:41Z`. The separate owned idle guest received SIGTERM through its original pidfd at `04:00:42.165810Z`. Its WSL client exited 15 at `04:00:42.1700784Z`. The original idle PS7 exit zero was observed at `04:00:45.8992694Z` and its enclosing tool returned zero separately.

Independent Windows readback found an empty watch directory and retained original outside evidence. A later ordinary guest read on a different boot matched the unused B06 D1 registration, preparation and preview, and found no consumed marker or submission claim. The exact attempt, PIDFD-output and completion directories were empty. The capacity and idle directories each held five metadata records. This later check reopened the retained held-stop evidence and checked directory entry names without opening any FIFO or saved result.

| Retained original record | SHA-256 |
| --- | --- |
| Entry capacity receipt | `83780ff4da1fbcfccc28da1e1e0707a0eb0f91dbec2dcb9ff22f6802518c48f9` |
| Entry capacity claim | `48c0a54c1397e81993cfa6af688d45937d071be81b03a8fd0e5e564f49f40bc0` |
| Capacity stdout and stderr | `6020b832791122ddec94c4470a85b0a8a0964c6ab8d1ab2d5d636175c94bb825` · `afc1ef24b97da82ca2f6746abefd44168e00884ce7ccc813c765f88395136509` |
| Windows watch request and start approval | `d2bc0b2146cd6316fdce00674a352095c6c8e7828e0fa1608a08ae629191a2a2` · `131e4070734ecee5d298c0b3231862244ed454a2b9a7e90ac7fef7e01eb505d1` |
| Authority join | `7b0617dbcfe2f628483165fb1d5e019872c226e70bdd3b205582be120d7a3e13` |
| Guest boot-entry and entry-boundary records | `e572d732572e1f6396a0ce73130350a05be802389c6990b4df83866fb8ac390a` · `bf1799bb1d8c9e936131f9d962850918aa57c38a248b848fc917162a388b8313` |
| Guest idle-session record | `26535fd1082c17673b502207c06a378e68f67a7a8c95b5d0b96eee580f8fd986` |
| Guest held check and pidfd stop | `1e9b623caed442e167678aac333f9805a83043ec798ca6d08de16e1af1c13d72` · `8cb1de4f8b375ab2469ad4861e0ee7f4258e1cc1d9a74b4a3abde9db8b7730fb` |

A prospective A08 would use a fresh nonce with the verified original templates and a corrected child authority-check fixture, subject to new B and A decisions. A07 stays held and supplies no native, comparison, timing or saved-reader credit. [Previous entry hold](ENTRY-06-HOLD.md)
