# M1 lifecycle review replay

The initial results remain in [the original fault replay](fault-replay.json). This follow-up covers the cancellation handoff, timing boundary, and supervisor fallback.

- Cancellation and publication meet at the store's final commit callback. Cancellation observed before that callback transfers ownership prevents publication. Once the callback owns the rename, a successful commit produces a committed result even if cancellation arrives before delivery. The tests exercise both orders through AnyIO cancellation scopes and repeated direct asyncio task cancellation, which is how the experimental CLI cancels.
- The immutable index stores a precommit sample and labels it `before_evidence_staging`. Its final elapsed and deadline overrun fields are null. The committed reply carries final timing and measured overrun. The client trace records when that reply arrives. A delayed commit test checks these representations against each other.
- A Linux guardian process is a second subreaper outside the immediate worker supervisor. A test kills the supervisor with SIGKILL while the substitute AVL is waiting for a child in a separate Linux session. The guardian reaps the detached process and the request publishes nothing. A request-specific process environment tag backs up cleanup if the guardian fails. The drain regression also checks that the directly managed worker exiting during the drain is independent of solver descendant cleanup.
- The loads completion marker records when the atomically written payload became available. A test delays the payload write past cutoff and verifies that the late row is excluded. A separate native test simulates an independent SIGSEGV between the timeout poll and kill and verifies that it remains a crash.
- The explicit deadline test runs with one allowed CPU, confirms the worker inherited that mask from the service, and checks the fake solver's effective CPU mask in procfs. An interrupted run saves one attempted operating point invocation and zero completed operating points. An expired waiter starts zero solver calls.

Use the authenticated B19 inputs and AVL 3.52 from the original replay. Run the request suite on WSL with the isolated source tree and a CPU mask. The focused deadline invocation uses CPU 16 directly.

```sh
export FW_SUCCESSOR_TEST_INPUTS=/tmp/fw-m0-b19/inputs
export PLANEOPT_M1_B19_DESIGN="$FW_SUCCESSOR_TEST_INPUTS/designs/flying-wing-1"
export PYTHONPATH=src:.
taskset -c 16-23 python -m pytest -q tests/test_fw_successor_service.py tests/test_fw_successor_store.py tests/test_fw_successor_client.py tests/test_fw_successor_native.py tests/test_mvp_screen_service.py
taskset -c 16 python -m pytest -q tests/test_fw_successor_service.py -k single_worker
```

The [machine-readable follow-up results](fault-replay-review.json) record the exact source hashes, test outcomes, and CPU masks.
