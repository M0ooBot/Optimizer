# M4 cruise stability replay

Run `PYTHONPATH=src:. python tools/fw_m4_stability_replay.py --check` from the repository root in the project environment. It binds all 24 cruise rows in the [12-panel CSV](../../m3/expanded/expanded-cold-cases.csv) to the [saved result](../../m3/expanded/requests/expanded-cold/result.json.gz). It recomputes W6 and W12 using the retained AVL derivatives, trim and matched inertia. The [receipt](replay.json) includes the input hashes, per-case support, model bands and signed margins. It also compares with the archived six-panel trial as an example of case-by-case reduced-path comparison. The six-panel trial's numerical results and controlling cases can differ even when pass/fail labels agree. It remains ineligible under the [independent M3 mesh comparison](../../m3/mesh.md).

| Scope | W6 failures | Governing Cnβ (limit 0.040/rad) | W12 failures | Governing Dutch-roll damping (limit 0.080) |
|---|---:|---:|---:|---:|
| Cold | 12/12 | 0.022612/rad | 12/12 | 0.026681 |
| Warm | 12/12 | 0.022334/rad | 12/12 | 0.018119 |
| Both | 24/24 | 0.022334/rad | 24/24 | 0.018119 |

High-mass, aft-pack, power-off governs both requirements for each day. The warm case governs overall. All results are modeled. W6 uses the saved derivative bands. W12 uses the envelope of nominal and one-at-a-time perturbations. Its spiral threshold is represented as a maximum growth rate equivalent to the minimum permitted time to double. Evidence links are JSON pointers relative to the mission result, inside the receipt's `mission_result` object when wrapped. Plane UI can open the archive through **Run → Open mission result**, and the agent can use `get_mission_stability` for a saved result in the design's run folder. Both read retained evidence without starting a solver.
