# B06 D1 inert staging after the pre-start hold

On December 18, 2026, A prepared fresh custody for the already registered B06 D1 input under B decision `929bae36` and A decision `c5208ff3`. The previous attempt and its evidence stayed in place. The original empty Windows custody binding was `56fb37ce028f9dee1ccbcff514c0dca9e3ac130265369cdd76fa5b7ef77430a6`, and the original empty guest custody binding was `23a75d9636e283cf1e03cdf740c2e565d5cff903e5895ea5a7a8b42a8b025658`. [Prior held attempt](PRESTART-HOLD.md)

WSL restarted between the empty-custody checks and the metadata stage. The independent native Windows reopen retained the same custody binding and returned exit code 0, observed at `02:44:23.8350042Z`. The guest verified persistent custody and sealed a new full current-boot observation, `4029c54c8554e9231eacfee44beded6303ed4355b778f5aa3f1064a1f12d67e7`. That exact digest covered prewrite, staging and independent reopen on the same new boot. Earlier keeper, holder and admission evidence remained with the held attempt.

| Guest action | Actual exit code | Return observed (UTC) |
| --- | ---: | --- |
| Read-only prewrite | 0 | 02:44:29.6301934 |
| Exclusive inert stage | 0 | 02:44:35.0283628 |
| Independent reopen | 0 | 02:44:37.9256213 |

All three staged records matched forecast `5fdd85d0094935a980ef1b0495bd1cac858e670ce098088d5be4879d12d97c40`. An independent Windows readback verified the four original fresh-root identities and protected access to the three metadata files. The watch and clock roots were empty, and the outside root held only its custody proof. The watch template carried no effective Windows approval. The pending request contained a placeholder holder and empty acceptance, cohort, boot and idle-session references. The index remained prospective.

| Staged item | Bytes | SHA-256 |
| --- | ---: | --- |
| Watch template | 3,972 | `ebf68c08939e90129aa5a4fe83c850b12f89968e8e76b7bb2e154e16c26f8b07` |
| Pending request | 3,367 | `38e2196c942796175c09202fe84f2cb94386da194648e9511fb6d6b31a6b985c` |
| Inert index | 1,654 | `b51d85f5ea6b72d7ba07485c3d8ea7d3dc8a4901655266ac00223888e911630c` |
| Windows capacity wrapper draft | 9,907 | `0e079ddc224270c0f1896f2e9142ae01f889bf5d0aed84c6f20aa4ccf1e43675` |
| Windows idle receipt wrapper draft | 3,443 | `89af774be88bd36a77feb6632b577f1f02bab856b8f06be2524b720221752c8f` |

A authorized the two Windows wrapper drafts, which were created exclusively at `02:45:19Z`. The independent readback matched their raw digests and parsed both PowerShell sources. This stage ended with the wrappers unexecuted and without a reservation, watcher, solver, reader or registration consumption.

The previous hold keeps its original limits. Windows absence sampling covered six known generations. The admission checker, capacity console and idle console identities remained unrecorded. The two denied Linux descriptor reads remain a coverage gap. This inert stage adds only custody and metadata evidence. [Native acceptance requirements](NATIVE-ACCEPTANCE.md)
