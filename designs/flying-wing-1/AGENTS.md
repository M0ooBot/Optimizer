# Flying-wing design delegation

Apply this delegation for candidate studies in this folder. [Intent](intent.yaml) · [Flying-wing plan](../../docs/PLAN-FLYING-WING.md)

- Choose span within W1, area, taper, sweep, washout, airfoil by station, centre-section thickness and chord, fin height, cant, toe and area, elevon span and chord, pack and equipment stations, and the elevon servos' stations and orientations (move and turn them through the workbook's station and rotation_x/y/z columns; the 2026-12-10 default is flat). Fin cant stays below 90° within WingBuilder's supported and approved range. The 75° case is approved. Use a designer-approved catalog power set.
- Keep the aircraft tailless with one centreline folding pusher, two elevons with ±20° travel, fixed tip fins, no rudder, the declared construction and the requirements in the intent.
- Derive one W4 differential command from the room left at both installed elevons after adding the ±2° band to each signed AVL pitch trim. Use forward CG at launch, both CGs at cruise and aft CG at fast speed, on both days with power on and off. Check each roll direction. With ±20° stops, subtract the sum of the largest absolute trim and its 2° allowance from 20°. Keep that command fixed in the direct W5 launch roll check and the recommended CG search.
- Evaluate about eight candidates, then report to the designer. Return earlier if a locked requirement needs a change, a power set needs catalog approval or an input gap prevents meaningful assessment. The designer selects the build candidate and authorizes CFD runs.
- Save candidate bundles in `geometry/<revision>/` and study runs under `runs/`. Record the expected result before the run and capture the revision, verdicts, limitations and resulting decisions in `DESIGN_RECORD.md`.
- Preserve the workbook's literal field and unit rows. Add measured masses with sources beside the original estimates. Record changes to the installation and its station limits in the design record.
