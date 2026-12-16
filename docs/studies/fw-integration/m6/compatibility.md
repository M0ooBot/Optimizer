# M6.3 · Engine compatibility and rollback

The MCP development tools default to `legacy`. The explicit `fw-successor-m1` choice runs one finned warm forward expected power-off cruise case through stock AVL under Linux or WSL. The case's speed comes from the revision's declared cruise speed, and trim uses the installed mass and CG at the bound atmosphere. The successor development choice uses one numerical worker and leaves verification open. The M2 through M5 experimental methods have their own study entry points.

## Rehearsal

1. Call `screen_design` with the design and revision. Save the returned legacy run ID.
2. Call `screen_design` for the same revision with `engine="fw-successor-m1"`. Read its `list_investigations` catalog. The supported selection is `{"id":"direct_cruise","cases":["warm-forward-expected-cruise-off"]}`.
3. Pass that selection and the successor parent's run ID to `investigate` with `engine="fw-successor-m1"`. Duplicate copies of the selection merge into one fresh AVL trim. The child rebinds the installed mass, CG, atmosphere, declared speed, model and solver. An invalid selection invalidates the entire request. The child records its source run, selected case, dependencies, before and after trim states, and pointers to the exact saved strip arrays.
4. Open both run IDs using `get_evaluation` or `list_results`. Read the trim conditions and residuals with `get_operating_point`. Pass each `comparison.before` and `comparison.after` reference's run ID, case ID and evidence ID to `get_spanwise_data`. Follow its continuation until both arrays are complete. The child's binding checks match the input hashes, geometry, conditions, solver and policy before dispatch. If the earlier run stopped before capture, its comparison entry reports the omission. Each read uses the saved evidence.
5. Roll back by omitting `engine` or setting `engine="legacy"` for the next screen. Choose follow-ups from that legacy run with the legacy engine. The two engines require a parent created by the selected engine. Legacy `compare_to` keeps its original comparison rules. For successor comparisons, retrieve the two named saved cases.

The Python API exposes the same engine choices through `planeopt.mvp_screen_service.screen_design_request` and `investigate_request`. Use the same evaluation lock when submitting requests to the same service. The optional event-delivery client also accepts a saved successor parent ID through `submit_successor_investigation`.

```python
from planeopt.fw_successor_client import submit_successor_investigation

selection = [{"id": "direct_cruise", "cases": ["warm-forward-expected-cruise-off"]}]
receipt = await submit_successor_investigation(
    design_path, parent_run_id, selection, catalog_path, evaluation_lock,
)
child = receipt["result"]
```

## Regression selectors

Use the project's Python environment with `PYTHONPATH=src`. For the native case, set `FW_SUCCESSOR_TEST_INPUTS` to a directory containing the authenticated `designs/flying-wing-1` B19 revision and `catalog`, and use stock AVL on the Linux or WSL path. The native test counts the dispatches for the parent and the deduplicated child separately. It also probes a mixed valid and invalid request, an out-of-scope design copy and a stale input. It checks that the successful child leaves the parent's bytes unchanged and that both exact strip arrays can be read through MCP.

```text
python -m pytest -q tests/test_fw_successor_compatibility.py tests/test_fw_successor_client.py tests/test_mvp_screen_service.py tests/test_mvp_service.py
```

