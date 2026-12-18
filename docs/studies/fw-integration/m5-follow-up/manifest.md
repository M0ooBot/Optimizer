# M5 follow-up evidence inventory

The sibling inventory binds the 16 scheduled B19 requests, their result report, and every portable release chunk. It also binds the sealed M5 manifest and the native velocity trial that qualified the private binary for a full request. Text uses LF-normalized sizes and hashes. Archives use their stored bytes.

From a fresh checkout, use the standard library on Python 3.11 or newer.

```sh
python -m tools.fw_m5_followup_manifest
python -m tools.fw_m5_manifest
```

To inventory a finished campaign, run the first command with `--write`. Append `--partial` to write or verify an explicitly incomplete sibling inventory. The incomplete inventory lists each missing report, scheduled request, review, or release object.

The release retains committed inputs, results, native attempts, diagnostic evidence and receipt timing. Use the exact checkout used for timing when publishing. Use the release manifest digest as a trust anchor when distributing the portable chunks.

```sh
python -m tools.fw_m4_public --no-reference publish "$CAMPAIGN" "$RELEASE" m5-follow-up --checkout "$TIMED_CHECKOUT"
python -m tools.fw_m4_public --no-reference verify "$RELEASE" --complete --all-replays
python -m tools.fw_m4_public --no-reference verify-original "$RELEASE" m5-follow-up "$CAMPAIGN"
python -m tools.fw_m4_public --no-reference replay "$RELEASE" m5-follow-up cold-native-avl
```

The [native velocity report](native/velocity.md) supplies the separate replay procedure for the isolated native sample set. All verification and replay commands use the saved evidence.
