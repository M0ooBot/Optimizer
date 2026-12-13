### b06 (evaluation-cfbdc213877d4857a1a080f7148207c1)

| Check | Status | Governing evidence |
| --- | --- | --- |
| W1 | open | Sampled outer panel fits in 2 upright segments per half. CAD orientation remains open for tip_fin_left, tip_fin_right |
| W2 | fails | cold pack_aft fast power off: AVL static margin -12.01% MAC with ±3% MAC model band |
| W3 | fails | warm pack_aft cruise power off: AVL symmetric elevon +13.28° with ±2° model band |
| W4 | passes | warm pack_aft cruise power off: elevon_left reaches +20.00° at the model-band edge (+18.00° nominal) |
| W5 | fails | warm pack_forward launch power off: AVL roll travel margin -2.15° at \|pb/(2V)\|=0.07. W4 caps the full-roll command at 4.72° because of warm pack_aft cruise power off, which trims at +13.28° with a ±2° band |
| W6 | fails | warm pack_forward cruise: AVL Cn_beta +0.0124/rad (minimum 0.0400/rad), Cl_beta -0.1550/rad (must be negative). Cruise limit missed by Cn_beta |
| W7 | fails | warm: First stall at 368.7 mm (79.1% semispan, 50% 1% wing, 99% wing, 50% wing); elevon midspan lift fraction 97.3%<br>stall speed open. warm: First-section stall speed 8.79 m/s; maximum 8 m/s |
| W8 | open | Pending full CAD export. Sampled sections found a concern for the trial spar axis |
| W9 | open | Pending full CAD export |
| W10 | open | warm: Hand-launch screening requires designer approval<br>warm launch speed fail. Launch speed 10.5 m/s; maximum 10 m/s<br>warm thrust to weight pass. Static thrust-to-weight 1.09 ratio; minimum 0.5 ratio<br>warm climb rate pass. Full-throttle climb rate at least 2.73 m/s, limited by the model's 15° climb angle; minimum 1.5 m/s<br>cold launch speed fail. Launch speed 10.2 m/s; maximum 10 m/s<br>cold thrust to weight pass. Static thrust-to-weight 1.15 ratio; minimum 0.5 ratio<br>cold climb rate pass. Full-throttle climb rate at least 2.64 m/s, limited by the model's 15° climb angle; minimum 1.5 m/s<br>Propeller table evidence is extrapolated, held by up to 1288 rpm, Re 1.728e+04 beyond measured data (3 operating points). |
| W11 | passes | warm pack_aft cruise: Estimated cruise endurance 2.63e+03 s; minimum 480 s |
| W12 | fails | warm pack_forward cruise: AVL cruise modes miss: Dutch roll damping |
| P1 | bounded | Warm-day bare main-wing first-section stall estimate<br>low 7.523, expected 8.789, high 10.38 m/s<br>Eligibility ineligible. A must requirement failed<br>Blockers W2, W3, W5, W6, W7, W12. |
