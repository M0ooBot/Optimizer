# Supplemental constrained request

15 December 2026. The [paired matrix](../../m5-follow-up/campaign-protocol.md) owns nominal timing. The [M6 protocol](../PROTOCOL.md) governs interpretation. Keep the adverse sample outside the matrix. The M5 coordinator has released CPUs 8–23 for overlapping work within approximately 4–5 GiB of extra memory. Give M5 priority if pressure develops.

Use a new server and empty output directory on the Linux filesystem for one cold B19 request. Use logical CPUs 14–17, two retained workers, one math thread per process, lower scheduling priority and 4,096 MiB of scheduler admission. This tests a reduced allocation on a busy host. The admission budget is not an operating-system limit. Include all numerical work, captured attempts, verification, publication and final client delivery. Use the promoted stock arm from M5 with exact request-local sharing, immediate verified reuse and CG priority. No persistent native sessions or candidate binary.

Check the frozen executable and input hashes before execution. Require the full routine marker, no temporary sessions or blobs after publication, matching client and worker records, a clean pool close, attempt accounting and replay. Compare the mission inventory, governing results, coverage, roll directions, VSM and both flow5 checks with the nominal stock result. Identify any altered work before interpreting elapsed time. Record time to the two endpoint CG estimate independently of all nine stations. Keep missed targets and unexpected failures. Partial trials do not qualify and a target miss alone never stops the run.

~~~sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 BLIS_NUM_THREADS=1
export PYTHONPATH=src:.:$VSM_DEPS
taskset -c 14-17 nice -n 15 python -B -m tools.fw_m5_benchmark run \
  --arm promoted-stock --inputs "$INPUTS" --avl "$AVL" \
  --flow5-worker "$FLOW5" --cpus 14,15,16,17 --workers 2 \
  --memory-mib 4096 --output "$OUTPUT"
python -B -m tools.fw_m5_benchmark replay "$OUTPUT"
~~~

