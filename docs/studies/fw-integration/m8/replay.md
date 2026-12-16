# M8 public solver-free replay

Run from the Optimizer root with Python and NumPy available.

~~~sh
python -B -m tools.fw_m8.replay
python -B -m pytest --noconftest -q tests/test_fw_m8_roster.py tests/test_fw_m8_scoring.py tests/test_fw_m8_physics.py tests/test_fw_m8_replay.py
~~~

Use the command's optional output path to reproduce the deterministic [JSON record](public-replay.json). It records the four verified source hashes and the original section hash bound into the archived M4 receipt. It includes no wall-clock data. Exit 0 records the expected public control outcomes, with the archive anomaly labeled in the result. Exit 1 indicates a control regression. Invalid or absent source evidence also fails the command. The lower-level [physics command](physics.md) exits 1 on the archived propulsion anomaly itself.

- The M0 declarations supply 147 expected core cases. The M3 receipt contains exactly those cases, with no joined field differences on the mapped core identities. The roster compares requirements and saved legacy records. The M7 preview, dispatch, raw, summary and plot adapters need their own evidence. [Roster coverage](roster.md)
- Native evidence supplies 308 bare strips and 380 strips in each of 24 finned cruise cases. The W6 verdict and W12 nominal classifications fail on all 24. Twelve archived level-power records have valid reconstructed axial balance yet publish off and zero in the nested power metadata. Their identities and actual language remain in the record. [Physical checks](physics.md)
- Native yaw derivatives from the 12 power-off cases independently place warm high-mass aft off first. The positive control uses the archived per-case verdicts and frozen B19 governor expectation. When the rank-12 cold low-mass forward off case replaces the governor in both disposable reports, both wrong reports and their departure from the direct ordering are detected. Withholding the actual governor as an undeclared gap in both disposable arms also triggers findings from both arms. A separate manufactured example checks that improving the objective cannot override a failed hard constraint. [Scoring rules](scoring.md)

These are retrospective public checks. They establish no blind-sample accuracy, modern service conformance, physical validation or release qualification.
