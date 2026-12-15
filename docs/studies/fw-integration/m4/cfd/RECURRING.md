# M4 recurring CFD comparisons

The [M4 entry review](README.md) records the bare neutral B19 comparison, the archived neutral cruise sweep and independent reconstructions for two W12 cases. The recurring ledger adds the archived optimizer results for each separate approximation and each eventual combined configuration. It binds every comparison to the published frozen M3 result and the committed optimizer result for the same mission. See the [entry protocol](PROTOCOL.md) for the physical comparison bands and the [reduction protocol](../reduction-protocol.md) for the optimizer comparison bands.

The bare neutral 4° result covers one physical case on two OpenFOAM grids. Reuse requires the pinned raw AVL and CFD identities, unchanged geometry inputs and fixed-state method, and a reviewed benchmark source revision. The off/level finned mission states, launch cases and signed roll settings all need compatible CFD of their own. The historical finned neutral sweep remains a separate pitch sensitivity. W12 reconstruction compares equations to the saved optimizer modes on matching mass, inertia and aerodynamic inputs. Rate derivatives, inertia and independent dynamics remain open physical evidence. flow5 stays separate from OpenFOAM and from the mission requirements.

The numeric ledger lists the frozen M3 values, then the current direct and experiment values and each direction of comparison. The change flag compares verified commands, force settings and declared physical conditions. Seed and estimate diagnostics are retained separately. An estimate or declared gap is unverified. Each case records available loads, margins, observed or estimated commands, and a hash for its saved state. Decision changes, signed roll coverage and governor, grid recommendation, day guard, launch checks and the seven frozen holdouts are visible independently of numerical differences. The direct comparison with M3 is observational across the archived package fingerprints. Paired M4 arms must use the same package fingerprint. Candidate ranking requires a geometry pair. The current study uses B19 throughout.

## Generate a checkpoint

Use the Python project environment from the repository root. Generate the ledger beside its intended publication location so the evidence links remain relative. The raw receipt mode checks the local project metadata against the campaign pin. It also accepts the pinned LF digest after converting CRLF line endings in that file. Archived source members are checked byte for byte. Each invocation covers one paired round and lists pending receipts. Repeat for each warm round when that evidence is needed, and use a different output folder for each round or checkpoint. Generating the ledger starts zero native solvers.

```sh
export PYTHONPATH=src:.
python -m tools.fw_m4_crosscheck "$M4_CAMPAIGN" "$LEDGER_DIR" \
    --checkpoint separate --round cold --date 2026-12-14

python -m tools.fw_m4_crosscheck "$PUBLIC_RELEASE" "$LEDGER_DIR" \
    --public-campaign separate --checkpoint separate --round cold --date 2026-12-14

python -m pytest -q tests/test_fw_m4_crosscheck.py
```

For the accepted combined configuration, use its standalone campaign and pass its name in `--public-campaign` when reading from a public release. The JSON records the relative public release path, campaign, sample label and content hashes. In public mode, `campaign_sha256` identifies the campaign's nested `comparison.json` object in the release index. Retrieve the referenced native archive with the publication tool's `materialize` command. The Markdown lists reviewed and uncovered totals, pending arms, the bare comparison on both grids, case coverage and the owner, decision impact and next action for every open CFD or physical finding.

[Entry ledger](LEDGER.md) · [OpenFOAM proposals and cost estimates](PREPARATION.md)
