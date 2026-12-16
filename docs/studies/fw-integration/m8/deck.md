# M8 independent AVL deck construction

The solver-free constructor reads authenticated WingBuilder light exports and builds the paired stock-style lattice and section profiles in memory. It uses the independent workbook and export verifier, transforms aft/right/up geometry explicitly, and projects each chord onto the local section frame derived from adjacent leading-edge segments. The signed elevon hinge comes from its original line endpoints and section-plane intersections. Main-wing quarter-chord intervals supply reference area and mean aerodynamic chord. The sampled fin and exported cap bound projected span. The independently reconstructed installed CG can bind the moment reference for a matched trim.

The deck covers one 12-chordwise-panel mesh policy, explicit right and left surfaces, one section row per export station, the shared mirrored hinge axis and the independent sign of each roll control gain. It also constructs single-operating-point command scripts for fixed angle or matched lift, fixed pitch or matched moment, independent signed helix and roll, and explicit speed and density. The comparison rejects unrecognized commands or cards that could shift a verified reference or geometry. It verifies that finite commands and any retained initialization guesses precede the solve and that captured outputs follow it.

~~~sh
python -B -m pytest --noconftest -q tests/test_fw_m8_deck.py
~~~

| Public check | Result |
| --- | --- |
| B19 M4 bare, fixed neutral controls at 4° | All 286 section rows and 308 strips. Reference area 0.2557684742 m², MAC 0.2911011777 m and projected span 1.2940000001 m. Origin moment reference and signed command deck agree. Maximum normalized profile-point displacement is 9.27e−6 chords. |
| B19 M3 warm-high aft OFF cruise | All 382 finned section rows and 380 strips. Deck moment reference agrees with independently reconstructed mass and CG at the actual aft battery placement. The M0 cruise speed and atmosphere and requested CL and pitch coefficient agree with the retained command. Maximum normalized profile-point displacement is 1.04e−5 chords. |
| B19 M3 warm expected 10 m/s OFF signed roll | Separate recorded ±0.07 helix commands, matched parent lift and pitch, and final differential commands of ∓7.48683°. A sign inversion is rejected. |
| B06 frozen light export | Generated a complete uncut finned geometry deck with 264 sections and 284 strips. Internal readback checks the deck, control and profile inventory. A compatible archived B06 stock AVL geometry/command capture remains unavailable to this replay. |

The airfoil generator uses independent arc-length interpolation of each exported polygon, with 50 cosine-spaced points per branch including the shared leading edge. The archived sidecars use cubic repaneling. Profile comparisons allow 2e−5 chords of point displacement for these public matched cases. Section positions and chord use 5e−8 m absolute tolerance and incidence uses 5e−7°. Control rows, reference dimensions and command identities use a 1e−8 absolute replay bound. Fault tests include unchanged array counts with altered chord, changed interval panels, a wrong signed gain, substituted sidecar coordinates, a shifted reference and a hidden surface angle override.

The generated deck is an independent numerical-control input. It has no archived native output of its own. New parents and edits need fresh stock direct controls, governing and boundary states, native field comparisons and physical evidence under M8. B19's archived loads remain separately checked, and B06 remains a development geometry. Propulsion interaction, structural motion, cutouts and W9 clearance remain outside this lattice. [B19 bare native archive](../m4/cfd/README.md) · [Expanded native evidence](../m3/expanded/expanded-results.md) · [Original B06/B19 fixture lineage](../m0/fixture-manifest.json)
