# Paired clock check after the pre-reservation hold

After [the clock hold](CLOCK-HOLD.md), Windows again reported December 17. Fifteen read-only pairs from one warm WSL connection, taken at the start, middle and end of a 60.5 s interval, bounded WSL UTC **353.941 to 354.379 ms behind Windows UTC**. Each guest UTC read had guest monotonic readings on both sides. Windows UTC and performance-counter readings bracketed each request and response. The individual Windows UTC brackets were 0.447 to 5.402 ms wide.

| Measurement | Observed result |
| --- | --- |
| Common guest lag, first, middle and last bursts | 353.941–354.379 ms, 353.862–354.464 ms and 353.843–354.392 ms |
| Windows elapsed UTC compared with its performance counter | −51.3 µs at the request edge and +23.3 µs at the response edge |
| Guest elapsed UTC compared with its monotonic bracket | −5.497 to +1.648 µs |
| One fresh WSL command 8.230 s later | 264.247–380.341 ms guest lag, consistent with the narrower warm result |

Neither the warm interval nor the fresh command exposed another clock step at the measured precision. The fresh command has a wider uncertainty because its Windows bracket includes command startup and return. The observation does not identify the cause of the earlier date change or establish clock behaviour after the checks.

The native release launcher polls for the Windows response every 50 ms and requires the response timestamp to be at or before the guest’s current UTC. The measured lag can cause an otherwise genuine response to fail that check. Admission remained held. The clock probes exited cleanly. A future startup, entry, release and close each require their own paired evidence under the approved controls, with the original clocks and freshness rules preserved. [Fresh time evidence decision](https://github.com/M0ooBot/Optimizer/commit/fec97150)

## Separate measurement after WSL became idle

After WSL stopped naturally and a new guest boot was observed, a fresh read-only probe took 15 pairs from 23:47:34.235 to 23:47:55.376 UTC on December 17. Its common guest-lag interval was **−0.254 to +0.214 ms**, which includes zero. Individual Windows brackets were 0.468 to 3.491 ms wide. Windows UTC minus local elapsed time measured −35.6 to +54.9 µs at the request edge and −30.3 to +30.9 µs at the response edge. The guest difference was −5.660 to +3.109 µs, calculated wholly within the new boot. The original clock-only WSL client exited zero.

The new sample is consistent with clock agreement at the measured precision. The boot transition and paired values document the observed change in agreement. The cause remains unresolved, and the sample carries no launch authority.
