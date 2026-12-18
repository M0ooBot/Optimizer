# Installed B06 Bash handoff smoke

The guarded smoke sourced the local Bash helper, printed its help and saved run IDs, unpacked and verified a fresh copy of the bundled example, previewed the 2.5° parent via the installed MCP client, and compared the original parent and 3.5° edit via the installed CLI. Sourcing the helper defines paths and functions in the current shell. The preview uses the freshly unpacked design. The comparison reads the two original, hash-bound saved evaluations and emits JSON to stdout.

Set `B06_SETUP` to the local Bash setup file. Run the tested sequence in Bash on Linux or WSL.

```bash
source "$B06_SETUP"
b06_help
b06_ids
B06_WORK=$(b06_new_work)
b06_preview "$B06_WORK" b06 stock-direct-v2
(set -o noclobber; b06_compare > "$B06_WORK/receipts/comparison-original-v2.json")
printf '%s\n' "$B06_WORK"
```

`b06_new_work` prints the new private work directory. The example is in `$B06_WORK/b06-example`. The installed client writes the preview receipt in `$B06_WORK/receipts/b06-stock-direct-v2-preview/`. The guarded invocation redirects comparison stdout into the separate file shown above, with overwrite protection.

The original preview request and response matched byte for byte. Its plan retained the original B06 direct-v2 fingerprint. The event stream recorded the plan with zero case dispatches and zero native starts, and the working copy acquired no saved runs. The comparison reauthenticated both retained result indices and matched the original comparison artifact byte for byte, including 138 matched and 21 unmatched cases per side. [Original comparison findings and evidence](b06-washout-comparison.md)

| Original comparison input | Run ID | Result index SHA-256 |
| --- | --- | --- |
| B06 parent, 2.5° | `fw_routine-20da0add3f314b86850fdcdc79140686` | `c4bfe27a13d32cd04c2b048c609b8287e44393e77e1a6c2119bf70e2a0634ae4` |
| B06m7 edit, 3.5° | `fw_routine-59b8a7d333dd4d1a96ae6467e84097c9` | `77f5af01c67027ebe3a5b194f226c954328cb9717988cbe7e55adaf8eebcf643` |

The first Windows precheck stopped before WSL entry because it imposed a 7 GiB free-memory threshold. The admitted check used the approved 5,120 MiB Windows floor, with 6,563,888 KiB available at entry. The guarded scope reserved 4,096 MiB and allowed 180 s for execution and cleanup. It used eight CPU slots, one thread per numerical library, a 12 GiB hard memory cap, zero swap and inherited `UMask=0077`. The attached service completed in 7.337 s with a 272.9 MiB memory peak and zero swap. Submission through committed preview receipt took 0.923532293 s. The original service, output-copy and server waits were zero. The client observed the server pidfd exit, and an independent guard invocation verified scope closure.

| Artifact or binding | SHA-256 or commit |
| --- | --- |
| Installed package source commit | `5802e9571bf9dc53b42ba4374b77bada65f98843` |
| Installed wheel | `8ae9a1c604eec85d66c785d17608fdf5cdd695f94792f97bc71662d56c509652` |
| Installed model | `bdb875c46cb0b6e30246952d03929a9303495b90430d7d837f586ef11120667a` |
| Bundled example | `51b95c2bf2cb67b1632090dd3f1ceaa5bdf7565be560fa235e32ba4bc06b10a3` |
| Example verifier | `d2093d570e363ec1d2f2abac20f389ea3317ba3e1201fadb9fffe9b1295c2e6c` |
| Local Bash helper | `bfa09968a9c47f4b3dc95a83b2022bdb0abb60826a531755ff99b1add5f9a2cc` |
| Smoke command script | `fe75f21ed93524174a057f551294987fff0b22bdbed1d239d2107fa616d6a783` |
| Guarded launcher | `9d28f6877fcb35b99d34646590b261b9854a707fa6fc9e1c54cae05cc51a6299` |
| Guard | `2c785344759a3a9e98954af4d8faa85034d8191ac6fa7b53e62a2ff62b4e23e7` |
| Preview request | `34f43c18e75288b1cd7b318f66a35068f235eb1abd5eb832fba10a6deb4a113f` |
| Preview response | `711988697f25939993d89bdec6a5cf40f6e98028257e4669f057fe2b9d5202a2` |
| Plan fingerprint | `047098a174481703c33267e93babb88af43b7c8ad95d67be8ccb460106c4c1eb` |
| Preview receipt | `f518dc20b14fad40983aa1083a92dfe08fcc6b5a999910f1afba6c6c67981e2e` |
| Preview delivery | `715d39fbcd1392c8054f2ac61e4e179497559d21e3fc1100af0d928f6d561a0a` |
| Comparison output | `669e4fa3a3da158b13ae64e393255479ba82c22d9978f61afd8202543771a7fb` |
| Guard observation ledger | `75553151b358a4d49cca4581cdf0e515792f0d97eded8cd73251b103639139ca` |
| Guard terminal | `ce10d6ad1e46ea7312fb5fe342db6fa8cf30e20db12854239888dbf466e6a3d0` |
| Independent closure | `a722b52e78134d36708a078595298ae803eac7868e4aa70439e18a458e1d1bbe` |
