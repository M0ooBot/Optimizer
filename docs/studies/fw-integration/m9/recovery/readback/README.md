# C-STORAGE-02 saved-client readback

After the guarded storage block closes, select the first method marked `verified_offline` in the registered order archive, chunked, dedup and incremental. This elects archive. Require the exact reviewed hashes of the closed block and archive stdout, then check the Windows lifecycle receipt, synchronization, whole-tree reopen and original seal. A selected result that fails verification stops the readback. [Closed variant records](../variants/README.md)

Bind the selected run ID to the sealed B19 first warm D attempt and the owning `flying-wing-1` design. Recheck the exact result and scheduler digests before and after both client reads. The storage block already checked every saved file against the inventory. This readback checks the saved indexes again and exercises the bytes required for one bounded client request.

Use the exact Optimizer candidate wheel and historical MCP client at `de3bd999`. The MCP client starts a fresh installed stdio server rooted only at the chosen destination. It uses a separate empty catalog and private temporary directory. The one selected request is `get_spanwise_data` for the first eight rows of `warm-expected.cruise.pack_aft.level:native-strips`.

Use the exact Plane UI modules at `ab64350cd9e9277579e2417f2d2068f5659f8c9e` with the same installed Optimizer reader. A separate fresh process calls the pinned `read_result` bridge on the same in-place design and series. The comparison binds the IDs, first row, row count, column units, continuation and values through exact canonical JSON. It writes a path-free summary and keeps the original request, response, receipt, progress and local process logs for review. This is an installed MCP saved read and an in-place Plane UI bridge read. Full browser rendering, service delivery, separate geometry and diagnostic reads and qualification remain pending. [M7 publication interface](https://github.com/M0ooBot/Optimizer/blob/38b1db92f2db836a5585f66959050f8e99e24347/docs/studies/fw-integration/m7/recovery/INTERFACE.md)

Use a fresh holder named `C-STORAGE-READBACK` on the shared repository lock. The guarded local launcher provides `prepare`, `hold` and `run`. Keep the holder terminal open until the readback processes and descendants have exited. A Linux descendant guard adopts any MCP server left in a separate session after client timeout or interruption. Inspect the private process traces before release. If cleanup lacks a `clean` record, retain the holder and independently confirm the absence of both reader processes and their descendants. Keep raw receipt locations and original operator paths local.

~~~sh
state="$HOME/fw-m9-storage-recovery-02"
campaign="$HOME/fw-m9-candidate/b19/live-01"
IFS= read -r scratch < "$state/scratch"
python3 -I -B docs/studies/fw-integration/m9/recovery/readback/destination_readback.py \
  --common "$COMMON_GIT" --holder "$HOLDER_BINDING" \
  --block-logs "$state/block" --block-scratch "$scratch" \
  --attempt-record "$campaign/b19/warm-1-d/attempt.json" \
  --operator-plan "$campaign/operator-plan.json" --ui-repo "$HOME/repos/Plane-UI" \
  --output "$state/readback"
~~~

The focused tests use tiny records and a solver-free bridge double.

~~~sh
python3 -I -B -m unittest discover -s docs/studies/fw-integration/m9/recovery/readback -v
~~~
