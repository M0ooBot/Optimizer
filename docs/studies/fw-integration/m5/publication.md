# M5 portable evidence

Publish committed M5 samples with the content-addressed M4 release tool. Point `--checkout` at the exact LF checkout used for timing and keep raw evidence available for source verification.

```sh
python -m tools.fw_m4_public --no-reference publish "$campaign" "$release" m5 --checkout "$timed_checkout"
python -m tools.fw_m4_public --no-reference verify "$release" --complete --all-replays
python -m tools.fw_m4_public --no-reference verify-original "$release" m5 "$campaign"
python -m tools.fw_m4_public --no-reference replay "$release" m5 cold-queue-direct
```

Rerun publication as samples commit. Use the release's own `release.json` SHA-256 as a trust anchor. ZIP chunks hold deduplicated source, native artifacts, observations, case-to-attempt links and telemetry. The standalone command above stores all bytes locally. Omit `--no-reference` to reuse the pinned M3 evidence and distribute that reference with the release.

Publication retains each pair's full per-case comparison and recorded review. Offline replay checks sample provenance, real AVL process and evidence joins, cleaned worker traces, reservations, committed replies, and milestone timing. Committed recovery requests are included separately. Local paths and machine identifiers are redacted in public evidence. The raw comparison and its private inventory preserve the original bytes.
