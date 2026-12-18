# Plane UI readback of the B06 washout study

The installed Plane UI reopened both completed stock-direct-v2 saves. The exact local launcher matched both saved operating-point responses to the installed Optimizer reader, then exited with wait status zero after SIGINT delivery through its original pidfd. Independent Chromium sessions selected the original B06 and edited B06M7 saves and verified their saved evidence and browser exports. Both operation guards independently confirmed clean closure.

| Saved revision | Browser opened with case confirmed | Sum of 21 export downloads | Native wing-loading export | Guarded service runtime |
| --- | ---: | ---: | ---: | ---: |
| B06 | 1.364 s | 0.645 s | 0.025 s | 33.720 s |
| B06M7 | 1.222 s | 0.602 s | 0.027 s | 31.693 s |

Opening runs from browser startup through confirmation of the saved run and operating case. Each export timer runs from the click through reading and decoding the downloaded JSON. The export sum excludes case selection, screenshots and evidence equality checks. An edited-session preflight stopped before unit creation when available Windows memory fell to 6,726 MiB under the initial phase threshold. The later authorized session used a 4,096 MiB claim and opened successfully. [Operation and artifact checksums](evidence.json)

Both browser sessions verified the 17 CG stations, 19 operating-point exports, 284 native loading samples, the nine-state VSM lift curve, W6 and W12 governing saved cases, and both disabled Flow5 dispositions. Seven VSM states had support and physical stall remains unresolved. Browser readback retained 13 warnings for each revision.

## Matched case evidence

At warm-expected pack-forward level cruise, the saved native strip arrays and the Propulsion reading were verified together. The readback showed 18.0855 W for B06 and 18.4151 W for B06M7. [B06 wing-load export](b06/wing-loading-export.json) · [B06M7 wing-load export](b06m7/wing-loading-export.json) · [B06 plot](b06/loading.png) · [B06M7 plot](b06m7/loading.png)

Both signs of warm-expected initial power-off roll at the high pitch offset have empty signed travel intervals. B06 has endpoints +0.2851° and −0.2851° and a −0.5702° empty-interval margin. B06M7 has endpoints +0.84085° and −0.84085° and a −1.6817° empty-interval margin. The two signs use helix −0.07 and +0.07. [B06 minus](b06/off-high-roll-minus-export.json) · [B06 plus](b06/off-high-roll-plus-export.json) · [B06M7 minus](b06m7/off-high-roll-minus-export.json) · [B06M7 plus](b06m7/off-high-roll-plus-export.json)

The displayed motor station is (368.7, 0, 16.0) mm. The thrust point and nominal 254 mm disc station are both (401.0, 0, 16.0) mm. The root-chord axial screen shows possible motor overlap and disc separation at the root chord. The model is uncut. W9 remains open for the actual motor envelope, swept propeller and 15 mm post-cut disc clearance in CAD. [B06 installation](b06/installation.png) · [B06M7 installation](b06m7/installation.png)

## Reopen a prepared two-run study

Start the installed local launcher supplied with the study. Open the loopback address it prints and append the fragment below. From **Revision / saved run**, pick **b06** or **b06m7**. Use **Operating case** to choose a saved point and **Export JSON** in a result panel to retrieve it. Press **Ctrl+C** in the terminal to close the reader.

~~~text
#results?aircraft=flying-wing-1&study=b06-washout
~~~
