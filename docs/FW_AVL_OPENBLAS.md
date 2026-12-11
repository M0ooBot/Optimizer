# Historical AVL build experiment

On December 11, 2026 the team compared the installed AVL 3.52 executable with two private builds of the same upstream source. Both used the vendor's OpenBLAS Makefile. The experiment changed compiler and link settings. The approved integration uses the installed stock AVL executable and reports its SHA-256. The optional A trial stopped before returning a result when the designer set the stock-solver boundary. [Approved evaluator specification](FW_3_READINESS_SPEC.md) · [Runtime measurements](FW_RUNTIME_PROFILE.md)

| Artifact | SHA-256 |
|---|---|
| MIT AVL 3.52 source archive | `0b588ecea9222f5b625d0af0c87ae31daf3cdba1532cf0bbb36f93d6e854849b` |
| Installed bundled-LAPACK AVL | `fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a` |
| OpenBLAS AVL with upstream `-O` | `2da0d9e5a9a6df5d02b9eb0da9ae712b804ab4b1b47ac876148e8c73c906857f` |
| OpenBLAS AVL with `-O3` | `c9dc0d4116c7d4bc57af9edeadc9f0880b1b725e4c7c82d640ba2ebc26752e88` |
| Staged Ubuntu OpenBLAS 0.3.32 shared library | `be2e7d119279836105e0361be92c78dbcd8a6e7357e74339bdbb32a5195ee35e` |

Eight production-driver states on the archived A and compact lattices used fixed angle and pitch, matched-lift pitch trim and both signs of matched-lift body helix. The tests alternated build order on one logical CPU on the same WSL device. All 15 checked outputs matched at AVL's output precision. A direct process inspection observed one native thread in the alternate executable. Source, library and executable identities distinguish this experiment from the supported stock runs.

| Four states per fixture | Installed median | OpenBLAS `-O` median | OpenBLAS `-O3` median |
|---|---:|---:|---:|
| Archived A geometry | 3.621 s | 1.979 s | 1.697 s |
| Compact geometry | 0.575 s | 0.416 s | 0.296 s |
| Eight-state total | 17.362 s | 12.027 s | 7.887 s |

Complete compact runs in the historical evaluator took 307.59, 306.58 and 306.05 s with the alternate executable. Those runs included Optimizer overrides inside the AeroSandbox lifting-line path and cannot establish performance for the stock-solver integration. [Case and stage evidence](FW_RUNTIME_PROFILE.md)
