# Windows clock rate observations

After the [entry clock hold](ENTRY-CLOCK-HOLD.md), one Windows-only diagnostic using source SHA-256 `5e65948041a5d362b9c5cb6bd38d45114080dae3aa5e9f493d29920179598221` returned a 10 MHz QPC frequency in its header and held before completing a measurement window. The first precise time-adjustment query raised an entry-point error when called through `kernel32.dll`. The original PowerShell process exited with code 1 at 00:19:22.7231279 UTC on December 18. The foreground wait was observed at 00:19:22.7386274 UTC, 676.825900 ms after launch on the local monotonic clock.

| Original evidence | SHA-256 |
| --- | --- |
| Stdout, 450 bytes | `e27a0f213c0496e434a3c8dacfc60ec732860304c91216fc88f7767cb8ae14d0` |
| Stderr, 429 bytes | `6022878044c1b0a7866c05e8a53354c632c8e7d95774448b31eae502f2f984ce` |
| Original foreground wait | `9ae83004457e6d90ec3b15657b10d8bc615da8156aaa9a5fc1e610c3b936d649` |

The first invocation produced no rate measurements. Microsoft lists the `Api-ms-win-core-version-l1-2-3.dll` contract for the precise adjustment getter. [Microsoft Win32 API requirements](https://learn.microsoft.com/en-us/windows/win32/api/sysinfoapi/nf-sysinfoapi-getsystemtimeadjustmentprecise)

The revised diagnostic, SHA-256 `5cd285c4beca154c607cfd00432004d5818bb3f29277e4f2ae6aea6e1a7e2c0f`, used that documented API-set binding with System32-only lookup. The first adjustment call raised a wrapped argument-null exception naming `path1`. This invocation also completed zero windows. The original process exited with code 1 at 00:21:33.0582272 UTC. The foreground wait was observed at 00:21:33.0738731 UTC after 633.410000 ms on the local monotonic clock.

| Revised invocation evidence | SHA-256 |
| --- | --- |
| Stdout, 515 bytes | `f715115651d0367bc82db75b7207e38038c7036c071d056114bc8e0c8db23ba1` |
| Stderr, 375 bytes | `e1b7b75198dad4b23ad1dda0fefc2c552060b86d3b734ec15a2fa98dfe3b5dd4` |
| Original foreground wait | `921f6188f044886ba204ef027758223610868b15b84a876cd38fd01d1f213a34` |

These two outcomes leave the precise adjustment setting unobserved. Neither invocation reached the native UTC and QPC measurements.

## Completed local comparison

The diagnostic at SHA-256 `0b48d750bbfd8e31e4b831600c8be2f1fbb375cdbe539a856fd7af74b7586e2e` sampled explicit native precise FILETIME and managed UTC, each bracketed by the same native QPC. It completed six nominal 140 ms windows and three nominal one-second windows, with five observations per window. The original process exited with code 0 at 00:23:20.5077658 UTC. The foreground wait was observed at 00:23:20.5237962 UTC after 4.837553400 s on the local monotonic clock.

| Requested windows | Actual QPC elapsed across both sources | Precise FILETIME UTC minus QPC | Managed UTC minus QPC |
| --- | ---: | ---: | ---: |
| Six at 140 ms | 181.778–200.579 ms | First window −13.2 to +22.8 µs. Other five +19.4 to +21.1 µs. | +18.2 to +22.5 µs |
| Three at 1 s | 1.040499–1.053850 s | +113.0 to +115.5 µs | +111.8 to +116.6 µs |

The table gives the outer envelope of each set of first-to-last brackets. Every one of the 45 individual managed-versus-precise UTC comparisons included zero after accounting for their different QPC read times. One constant relative rate compatible with all nine precise first-to-last windows is +108.633 to +109.013 ppm. The compatible managed range is +108.182 to +109.795 ppm. These intervals describe the sampled run. They support the scale of the earlier Windows UTC excess. They leave its cause unresolved and do not establish a general calibration or an admission tolerance. [Microsoft guidance on UTC and QPC](https://learn.microsoft.com/en-us/windows/win32/sysinfo/acquiring-high-resolution-time-stamps)

| Completed invocation evidence | SHA-256 |
| --- | --- |
| Stdout, 38,679 bytes | `6a902e9e0388d05c810beb0e878530c1561f5c943f99f159a00557b4599548b9` |
| Stderr, empty | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| Original foreground wait | `84b80997911421911b731e1e2a49b331283ce5499e2ef02a785f2464fda2a2ca` |

The calibration made no clock changes and invoked no WSL or stock operation. The precise adjustment setting remains unobserved.

## All-pairs trend sensitivity

For each calibration window, the analysis tested one common UTC-to-QPC trend across all ten interleaved Windows readings. It intersected the rate bounds from all 45 pairs with a prospective ±200 ppm range. With the original brackets alone, eight of nine windows admitted a common trend. That includes five of six nominal 140 ms windows and all three nominal one-second windows. In the failed short window, the minimum feasible rate from one pair was +108.277147 ppm while the maximum from another was +107.951629 ppm, an empty intersection. The two conflicting constraints both came from the explicit precise FILETIME lane.

In a separate sensitivity calculation, allowing 100 ns total on each Windows UTC difference, equivalent to ±50 ns per reading, made all nine windows feasible. The same failed short window then admitted +107.564797 to +110.154723 ppm. FILETIME and .NET DateTime represent time in 100 ns units. The sensitivity calculation assumes an allowance and does not establish the system’s rounding behaviour. [Windows FILETIME representation](https://learn.microsoft.com/en-us/windows/win32/api/minwinbase/ns-minwinbase-filetime) · [.NET tick representation](https://learn.microsoft.com/en-us/dotnet/api/system.datetime.ticks?view=net-10.0)

The ten original Windows timestamps within each startup, entry and close checkpoint from the [entry hold](ENTRY-CLOCK-HOLD.md) each admit a shared rate within ±200 ppm using their unpadded brackets. The held entry’s feasible interval intersects that limit at +65.390475 to +200 ppm. These are retrospective calculations of a prospective diagnostic. The earlier gate remains held. Use the original raw timestamps, full ±1 ms cross-host interval and strict live comparisons for admission.
