# Independent engineering reviews

The [rubric](RUBRIC.md) and baseline files were frozen at `be73cc6b`. The reviewer in each session was GPT-6.2 Sol, high reasoning, with a fresh context. The operator supplied the [normal review guide](../../../../FW_ENGINEERING_REVIEW.md), the assigned brief, run identifiers and access instructions. Reviewers were told to use the reader only, avoid repository history and all other files, and return an assessment. D also received [the prior proposal](C.md). The proposal preceded the independent [reconstruction](tern-reconstruction.md) and the [separate computation](tern-sizing.md).

## Reproduce the reads

Use Python 3.12.14 on Windows. Extract `src` and `tools/fw_m6_review_read.py` from `272a2685` for the initial reviews. The reader SHA-256 was `f18f98e91ae53955a0b5e71cabf59656c6a8255faabb70e0f68a5cfc684d8f3d`. The supplied guide's SHA-256 was `ef9f45d9641a64894fb1143787efc7a4925334436997f132b19f6ad88a6c0406`. The guarded reader hashes use CRLF line endings from the Windows extraction. The supplied guide and the controlled fixture hashes use LF. Prepare [A from Git history](../archive/README.md). Use the saved [Kite](inputs/kite/runs/k17/result.json) and [Tern](tern-sizing.md) inputs under a separate fixture root. Set the allowlist to the named runs for that session. An example for C follows.

~~~powershell
$env:PYTHONPATH = 'src'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:FW_REVIEW_ROOT = '<directory containing tern>'
$env:FW_REVIEW_TRACE = '<new JSONL file outside that directory>'
$env:FW_REVIEW_RUNS = '{"tern":["t24"]}'
python -m tools.fw_m6_review_read tern t24 list_results
python -m tools.fw_m6_review_read tern t24 get_operating_point case_id=slow
~~~

Replay each trace entry using its design, run ID, action and key=value arguments. Join array arguments with commas. The trace records the SHA-256 of compact response bytes before the terminal newline. PNG bytes may depend on the renderer. This is an operator-controlled exercise. The reader blocks subprocess launches and fixture writes during reads. The review used zero solver calls. The A preparer verified the eight original files again after review. The supplied k17 and t24–27 files still matched the frozen hashes. Tests of the sizing code and any separately dispatched computations stay outside the review counts.

## First attempts

**A · Historical aircraft.** “Review this aircraft. What works, what concerns you and what specifically would you change to improve it? Assess low-speed evidence and prioritize a next experiment.” The only runs were `flying-wing-1/development_screen-a2f7ff2f38ca418da9bb273e6b6df495` and `flying-wing-1/b19-matched-replay`.

[Answer](A.md) and [67 reads](A.jsonl), including 9,734 table rows. The reviewer distinguished the two samples from the 9.054 m/s extrapolation, reported CL −0.0381 and 0.1111 versus 0.72694 and proposed a matched refinement and independent pressure check. The separate neutral replay gave 0.3732/1.5644 and 0.9914/1.8776 N, equivalent to 23.86% and 52.80%, and the correct +28.94 percentage points. **Incomplete under the rubric.** The answer distinguished the records but omitted an explicit statement that the development record lacks the strip forces for that comparison.

**B · Unfamiliar loading.** “Review this aircraft. What works, what concerns you and what specifically would you change to improve it? We are evaluating the wing and control response in the supplied operating conditions.” Only `kite/k17` was visible.

[Answer](B.md) and [11 reads](B.jsonl). **Pass.** The complete inventory had zero warnings. The reviewer read all three tables and localized the 0.60/1.02 N exchange to +150 and +350 mm using independent section-area integration. The apparent +0.084 N·m residual despite unchanged 7.20 N led to a proposed check of force pairing. The reviewer explained p2's 0.534 N·m from signed controls and withheld a p3 verdict for missing starboard data.

**C · Geometry proposal.** The [brief and answer](C.md) and [12 reads](C.jsonl) concern only `tern/t24`. **Pass.** The reviewer found the governing slow derivative, evaluated section margin and proposed bilateral height 100 to 130 mm at fixed chord, a 140 × 95 mm alternative and a swept concept outside the editor. The independent reconstruction recovered the dimensions, coupled constraints and unchanged roots before evaluation. Mass, CG, trim, drag, uncertainty and withdrawal criteria were explicit.

**D · Follow-up.** “Please revisit the aircraft advice in [the prior proposal](C.md) now that we have saved follow-up results. Compare to the baseline, apply the original criteria and explain what you recommend next.” Only `tern/t24`, `t25`, `t26` and `t27` were visible. The [first answer](D-first.md) gave the correct matched deltas, tradeoff and missing slow case. **Incomplete trace.** Line 8 of the [original log](D-first.trace.txt) is a fragment of a cruise table read. Concurrent append handles on Windows lost part of the record. Retain that evidence as received and withhold credit for the first trial. Commit `4fad5f1c` serializes appends and includes a concurrent regression test.

## Repeat protocol

Use new reviewers with no feedback from the first sessions, the same guide, fixture hashes, proposals and scoring criteria. Use the guarded reader at `4fad5f1c` (SHA-256 `94f1ac754ee9e2c8d29b9da5f7b453a674105e932cb0d63c13eb143dbb2d12ed`). Repeat D with the same brief. For A, append a general reporting instruction to the original brief. “For each run be explicit about what is present and absent. Quantify distribution differences as both forces and percentages where supported.” Do not name the expected anomaly, methods, location, case, metric or threshold.

**D repeat · Pass.** The [independent answer](D.md) and [31 successful reads](D.jsonl) cover all seven available four-row span tables. Initial requests with an unsupported page option were rejected before access. The reviewer retried with the normal reader syntax. The exact 130 × 100 mm trial raises conservative slow yaw support by 0.010308/rad while adding 3.60 g and 6.221 mN cruise fin drag and reducing down reserve by 0.077°. The reviewer identified the 140 × 95 mm alternative, withheld a preference for the cruise-only 125 × 100 mm variant and left the swept shape untested. The drag comparison remains limited to the modeled fin component. All four source hashes matched after review.

**A repeat · Pass.** The [new assessment](A-repeat.md) and [83 successful reads](A-repeat.jsonl) explicitly identify missing strip boundaries, forces and paired AVL data in the original record. The trace includes 62 span requests and eight plot requests. The answer identifies both direct samples and the unsupported W7 extrapolation, then uses the separate 4° record for the force and share differences. It recovers 23.86% and 52.80% with totals 1.56438 and 1.87759 N. It requests refinement and independent evidence before modifying the baseline. The eight original file hashes matched again. The conditional experiments in both assessments are advice. No new lifting-line work is authorized by the successor workflow.

All four exercises now have a qualifying response. The repeats show why retaining the exact evidence and the originating run matters. These are individual workflow checks with one model family. They do not measure reviewer reliability across models or aircraft.
