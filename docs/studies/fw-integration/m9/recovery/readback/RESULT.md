# C-STORAGE-02 saved readback result

The installed MCP reader and pinned Plane UI bridge returned the same first **8 of 380 rows** for `warm-expected.cruise.pack_aft.level:native-strips` from the archive arm, the first verified arm in registered order. The case and series IDs, column units, continuation and values matched in canonical JSON. The page SHA-256 was `071b98d59a629a1a289deb00c7b3b211e3a194499e1171a319225e6a4ed79a25`. [Exact path-free summary](summary.json) · [Readback protocol](README.md)

Both fresh processes read the archive destination in place. The readback bound the closed block and archive receipts and verified the sealed result and scheduler digests before and after the reads. The private MCP request and response matched their receipt hashes, and the saved read generated no progress events. The MCP server started in 1.278 s and returned the page in 29.548 s from submission. These clocks describe one saved-page request. [Verified storage arm](../variants/README.md)

The holder ran from 05:30:56 to 05:32:28 UTC on 17 December 2026 at Optimizer revision `6598398e8fbe75f410b969d110197fcd18f13c2e`. Both reader traces closed with exit code zero. The guard signalled no adopted descendants. The exact LF summary SHA-256 is `ae6e72dedda278d0502887b73017540b5909c058bb5a6ec7b489f214c1b74000`. Raw client captures remain local.

This observation covers one page. Remaining checks include the other 372 rows, saved geometry and diagnostic reads, and full browser rendering. Service delivery and qualification remain pending.
