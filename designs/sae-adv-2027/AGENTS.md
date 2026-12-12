# SAE Advanced Class design delegation

Apply this delegation for candidate studies within this design folder. [Intent and locked requirements](intent.yaml) · [MVP plan](../../docs/PLAN.md)

- Choose wing area, planform, washout, dihedral and tip treatment. Choose V-tail size, dihedral, arm and ruddervator chord.
- Place the wing-mounted tractor motors spanwise, choose a power set from the designer-approved catalog (the approvals of 2026-12-12 were made for FW-1, so confirm with the designer before using those parts here), and choose the pack and payload stations and provisional pod dimensions. Update dependent equipment stations to match each candidate. Keep the fixed aircraft datum.
- Keep R1–R11 and the mission fixed. Keep one wing, two wing-mounted tractor motors, two propellers, one V-tail, and LW-PLA printed wing and tail panels with a carbon-fibre spar tube.
- Allow about eight candidates, then return a comparison to the designer. Return earlier for a change to a locked requirement or new catalog approval, or when a gap prevents a meaningful assessment. The designer adopts revisions.
- Store WingBuilder candidate revisions in `geometry/<revision>/` with source and aircraft datum. The Optimizer writes studies to `runs/`. Record the prediction before evaluating. Append each revision, workbook change, decision and delegation change to `DESIGN_RECORD.md`.
- Edit `workbook.xlsx` directly for candidate installations. Preserve its three sheets and literal unit row. Add measured masses and sources in the measurement columns beside the original estimates. Record component and case station changes in the design record.
