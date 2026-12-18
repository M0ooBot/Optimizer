# UI2 deployment discovery held at outside verification

Both authorized solver-free inventories returned zero on December 18, 2026. The independent detail summary and stock preflight stdout were byte-identical, each 169 bytes with SHA-256 `523131fa9ed7a94f335dcd4cf7181cbd750f86eee47639bd08b84a3e7d555b46`. The runtime seal was `60e0aae70ceaea872205af7c35246ae84957ffab68a98638968971eb803671b3` and the loader seal was `fcba03dd787cec18b392b59ca1c9bde9e0dcb92af7f7cb93083f10c7a006d89f`. Detail passed independent outside verification. Stock stayed held at that gate. [Authorized discovery scope](https://github.com/M0ooBot/Optimizer/commit/4324e2793f7b1aeea38c0796dd71c85b926832ad) · [Discovery plan](UI-DISCOVERY-PLAN.md)

| Original evidence | Independent detail | Stock preflight |
| --- | --- | --- |
| Guard receipt SHA-256 | `f35a4f4b49732fdd90da544c5c0a4657361763b6338e4be91487b8a1eeef3499` | `900c4d0110b69a4eb038802f91489cea4b7f382aa8756fbff8ba4a693fd2b4ee` |
| Guard journal SHA-256 | `bb8febb90f6609a82333ee286cfb66d4d47d14cccc1513360546c155e6bebc0e` | `28219e769fbd1dc2229fb040a6eab5f1c3d3c3032fb3a701e447cffda7609b14` |
| Original WSL wait SHA-256 | `632fc9ce419adbd5105be71a14daecddaa52fec48bee6e5818096465d30c0ea6` | `16c13142dff9a83076d754647134f95f3ad19764aac69f82f09a71b45ce0279f` |
| Original WSL exit and wait observed, UTC | 06:53:51.5077462 and 06:53:51.5100016 | 06:54:25.3140124 and 06:54:25.3153819 |
| Foreground zero return observed, UTC | 06:53:51.8684615 | 06:54:25.6547961 |

Both raw original WSL wait records retain UTC and QPC brackets for start, observed wait and stream settlement. Both streams settled without a capture error. The two guest admission calls also returned zero. Detail’s outside proof `6a705584c71d6f454821dcc732fdf49a0c04763f1b516f0caf97db80a8b8af14` records independent absence observations at 06:53:55.690329384 and 06:53:55.857896883 UTC.

Stock journal row 10, at 06:54:24.851807 UTC, records the original owned child absent from the membership snapshot while a process read still placed that same generation in the original scope. The row’s unknown and migration lists are empty. The next `after_workload` observation, the cleanup scan and the final pre-receipt scan each report only the guard, with empty survivor, unknown and migration lists. The stock guard recorded a zero exit and verified cleanup. These observations establish the sampled same-scope discrepancy and subsequent clean guard closure. They leave the discrepancy’s cause and any between-sample activity unresolved.

The independent stock verifier rejects any earlier `surviving_unlisted` entry. At 06:54:32.7901993 UTC the enclosing call was observed to return 2. The verifier emitted its hold diagnostic and supplied no result on stdout. The separate stdout capture returned 2 for the empty input. Later targeted physical checks recorded both original stock generations and the scope absent at two observations ending at 06:54:51.164673586 and 06:54:51.422854677 UTC. The original holder release was observed at 06:54:56.3770516 UTC. The held cleanup observation is `93134bc2f95557a0141bde164c906269d6d500d8d3b352ee4b0223e2614a4814` and the retained console record is `161f82e2dce984618a8373f4537f1883dbbab993f13765ba62c750c7c798d35c`.

The retained inventories and held teardown evidence are available for separate review. The stock outside gate remains held. No deployment freeze, preview, native solver or comparison credit follows from these results.

## Correction to the row 10 interpretation · 2026-12-18 07:03:30 UTC

I withdraw the statement that the group read established “that same generation.” The first process read matched the child’s start tick. The later group lookup used a numeric process ID. We cannot establish that it still identified the same child at the time of that lookup. The subsequent absence checks establish cleanup only at their observation times. The separate Windows claim also contains an invalid executable digest field. Both findings remain open and the original stock verification remains held. [A’s decision](https://github.com/M0ooBot/Optimizer/commit/457f4eb38fd7e388a39296b8e33b587625231c93) · [B’s assessment](https://github.com/M0ooBot/Optimizer/commit/3d71d4351ea8f1643487e05ac7e964265b9cbc58)
