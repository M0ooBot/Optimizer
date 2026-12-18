# M1 lifecycle fault replay

The Linux-only request supervisor owns one numerical worker and its AVL descendants. It acts as a child subreaper and verifies cleanup before the result store can rename a staged run. The service uses the same evaluation lock and snapshot primitive as the existing screens. The work cutoff includes queueing and reserves the lesser of two seconds or 20% of the caller limit for cleanup and publication. The ordinary hang watchdog stays active with or without an explicit deadline.

Replay from a frozen source tree with the project's locked environment. Point the fixture variable at authenticated B19 inputs with the expected `designs/flying-wing-1` and `catalog` subdirectories. The tests copy the design into a fresh directory for each request that writes. Put stock AVL 3.52 on PATH for the two real passes.

```sh
export FW_SUCCESSOR_TEST_INPUTS=/tmp/fw-m0-b19/inputs
export PYTHONPATH=src:.
python -m pytest -q tests/test_fw_successor_service.py --junitxml=/tmp/fw-m1-faults.xml
```

- **Queue and provisional evidence.** The test expires a contended lock waiter and verifies the queue is empty after timeout. Identical separately submitted requests get distinct records with identical input bindings. The case collector has deterministic output when completion is out of order or an identical result arrives twice. M1 dispatches one case, so the out-of-order test exercises the collector in isolation.
- **Deadline and cancellation.** A fake AVL starts a real child process and waits. A 12-second caller limit interrupts the single numerical worker, saves an incomplete case with one invocation and zero completed operating points, and verifies both fake AVL processes are gone. Ordinary cancellation reaps both processes and leaves no saved run. An independent stop-and-save test keeps the validated geometry and an unstarted case when stopped before dispatch.
- **Failure handling.** Separate tests kill native AVL and its numerical parent, omit native output, shorten the ordinary watchdog around a hanging subprocess, mutate a source file after provisional loads, and alter saved parent bindings. Publication fault injections raise ENOSPC while writing the staged index and raise a cleanup exception after process teardown. Both verify that no run directory is published.
- **Real reference.** The finned and bare runs emit provisional geometry and loads with matching run IDs, publish one native case each, and report zero lifting-line attempts.

The machine-readable record gives test outcomes and elapsed time. Test durations include the test harness and are independent of the experimental-client performance benchmark.

The [lifecycle review replay](faults-review.md) covers the follow-up cancellation, cutoff, and supervisor fault tests.
