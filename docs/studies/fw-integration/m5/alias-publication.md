# Immediate publication of exact mission aliases

The frozen M5 cold queue direct sample published its provisional CG update at **147.86 s**. The forward power-off cruise solve had arrived at 37.35 s and the distinct aft grid solve at 44.59 s. The scheduler reserved a worker for the already verified forward grid alias at ordinary grid priority. That reuse arrived at 147.86 s with zero native evaluations.

| Frozen client event | Receipt after submission |
| --- | ---: |
| Forward cruise, the exact producer of grid-0 | 37.345342 s |
| Distinct aft grid endpoint | 44.593683 s |
| Forward grid-0 alias | 147.860691 s |
| Published provisional CG and stability | 147.860807 s |

The [follow-up replay](../../../../tools/fw_m5_alias_replay.py) computes **44.593683 s** as the later of the two physical prerequisite receipts. This is an availability proxy on the recorded receipt clock, **103.267124 s** before the actual update. It assumes the same direct completion times and omits the coordinator's validation, event creation and delivery. It does not measure the follow-up or replace the frozen campaign result. The changed release of the worker slot can also alter later dispatch and timing. The live sample was left unchanged.

    python -m tools.fw_m5_alias_replay "$campaign/cold-queue-direct/client-events.jsonl"

The follow-up publishes exact aliases in the coordinator when the original verified operation settles. It validates the saved dense observation against the canonical case, retains the shared observation hash and source case ID, and applies the existing mission checks to the alias declaration. An alias keeps a normal case event, an evidence row and its dependency trace. It acquires no worker slot and adds no native calls, attempts or solver time. A misbound or incomplete source fails validation before the alias is published. Cruise aliases whose assessments need the installed inertia or propulsion context continue through the bound worker.

The change leaves independent aerodynamic scheduling alone. The distinct aft station still needs a direct solution. Powered trim still needs its seed, and direct roll still needs the settled common travel basis. The two flow5 checks stay subordinate to ready primary work.
