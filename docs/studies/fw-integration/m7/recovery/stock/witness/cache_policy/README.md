# Prospective loader-cache controller

The original toolchain manifest remains the reference. Only the generated cache’s inode, modification time and status-change time are eligible for a separately approved binding on a verified different boot. The cache’s canonical path, device, file type, ownership, permissions, links, size and bytes remain mandatory. Build01 remains held and its original discrepancy is unknown. [Policy scope](https://github.com/M0ooBot/Optimizer/commit/a72d5ddc8970570466c4661e954dba692fc674fe) · [Operator source decision](https://github.com/M0ooBot/Optimizer/commit/e4a93483daa6963bd952de3a247eeb6ce5799612) · [Mapping identity decision](https://github.com/M0ooBot/Optimizer/commit/2ddff9cb28819781efddba09f31d7056c9817317) · [Static diagnostic](../UI-TOOLCHAIN-DIAGNOSTIC.md)

## Evidence flow

1. Off lock, independently pin the exact initial source, command, profile, boot, namespace, mounts and original raw gate. `check_initial` authenticates that original observation before a proposal. `propose_first` binds the original raw manifest, observation, enclosed initial clock bracket and search commitment. Retain every attempt in the protected append-only authority, including incomplete and failed attempts. Independently approve the identical first record on the same boot before reservation. [Authority model](first_authority.py) · [Manifest policy](manifest_policy.py)
2. Reopen the actual original bytes against the independently trusted current authority head. `verify_evidence` joins selected programs, headers, startup files, dependencies, alias chains and scoped loader mappings to the immutable reference and independent search commitment. Each gate checks raw cache bytes and the retained path and handle brackets for its targets. The identity index checks shared links and rejects contradictory types or digests for a path or physical file. [Cache evidence source](cache_evidence.py)
3. After acquisition, bind the actual holder marker and owner generation. Use the original approved initial event and the authenticated pre-dispatch event to obtain `verified_pre_dispatch`. `check_ready` evaluates eligibility. A’s separate original GO must match that exact ready result and approved decision. `check_go` rechecks the time and runway from the actual GO observation before dispatch. The native command binds the selected driver, working directory and effective environment. [Operator policy](operator_policy.py)
4. `check_closed` verifies the actual dispatch bracket, original compiler wait, complete bounded raw streams and genuine attached caller callback. The post-wait and closure gates join independent physical absence samples for the tracked generations and the raw static ELF result. Release verification joins the original holder’s exact release marker and actual return, two further time-bracketed absence samples, and the independent observer’s actual return. Guest monotonic brackets stay in the guest clock domain. Actual attached return observations use their separately anchored host clock. [Operator policy](operator_policy.py)

## Exact budget for a future decision

| Phase | Latest holder-relative limit | Required evidence |
| --- | ---: | --- |
| Off-lock first observation | Before reservation | Seal the original observation and independently approve the binding, profile and gate schedule on the same boot. |
| Admission and actual dispatch | Strictly before +15 s | Reopen the approved initial inputs and finish current checks and the separate GO. |
| Compiler and original wait | Strictly before +30 s | Allow at most 15 s from actual dispatch including termination. Retain up to 65,536 bytes per stream. |
| Independent closure | Strictly before +50 s | Finish attached caller, physical checks, stream verification and static ELF inspection. |
| Holder release and outside return | Strictly before +60 s | Observe actual holder and final observer return and complete two final absence samples. |

Use the earlier of each independently approved absolute cutoff and the actual holder-relative UTC and monotonic limit. At the GO and actual dispatch, reserve all 15 seconds for the compiler, 20 further seconds for closure, and 10 further seconds for release. Expired approval, changed boot or insufficient runway holds the attempt. Price the full original qualification, evidence reads, handoffs and waits inside these limits before seeking authorization. [Existing build limits](../UI-BUILD-01.md)

## Offline verification and remaining work

From this directory, run the standard-library suite with Python 3.10 or later.

```sh
python -I -B -S -m unittest discover -s . -p "test_*.py" -v
```

The 49 checks cover strict reference and clock binds, independent search and mapping identity, stale and duplicate authority history, wrong-boot approval reuse, motion during a read, invalid gate prefixes, insufficient runway, missing genuine waits, mismatched static ELF evidence and incomplete closure. The integration fixtures compose the real policy and evidence modules, a synthetic authority backend and the operator through release.

A later operational review must establish a durable exclusive compare-and-append authority with a fresh external head, protected original byte custody and independently current source and clock pins. The original holder’s release text carries its path and disposition. A separately reviewed same-boot witness must supply the guest release timestamps, and a separately anchored host recorder must attest the actual outer returns. The validators check sampled records and do not themselves collect them. Actual exact commands, independent evidence producers, timing feasibility and fresh initial evidence all require a separate decision before any reservation or use.
