# B19 native cost attribution

Velocity summation took 51–64% of the isolated native process, more than the 29–40% spent in LU factorization. Even perfect reuse of the factorization alone leaves most of this work. The next experiment checks whether isolating the thickness pivots repairs the known correctness defect. Stock AVL stays fresh per operating point.

[Protocol frozen at d92a73f8](protocol.md) · [Captured outputs, counters and host snapshots](profiles.tar.gz) · [M2 source and build evidence](../../m2/avl.md#native-attribution)

| Archived state | Wall s | VELSUM calls / s | DGETRF calls / s | DGETRS s | VVOR s | Peak RSS KiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| trim-repeat | 34.94 | 5 / 22.236 | 385 / 10.214 | 0.543 | 1.562 | 1,217,732 |
| roll-positive | 26.78 | 3 / 13.807 | 383 / 10.452 | 0.554 | 1.646 | 1,217,664 |
| roll-negative | 26.14 | 3 / 13.450 | 383 / 10.354 | 0.480 | 1.536 | 1,217,604 |

Each fresh process performed one large factorization of order 4,560. The counts also include the small systems used by the surface calculation. All three states returned zero exit status. All 15 output files matched archived stock byte for byte, including CPOML. No retries or lifting-line calls occurred. The archived floating-point underflow and denormal notes remain in stderr. These isolated samples include native output writing and exclude Python evidence processing and publication. They support cost attribution only.

The runs took place in WSL on an Intel Core Ultra 9 285, CPU 16, on 15 December 2026 at 18:25–18:27 UTC. The host snapshots list a separate Python process. No OpenFOAM process appeared in the sampled high-CPU list. The machine also supported ongoing development. The experiment used the M2 corrected stock diagnostic with SHA-256 3f0a5631a79b9f46483b185c5876a467b7f5fcf28a803c05bd572b7bde6dc4e0, verified against profile-corrected/build.json from the M2 archive. The installed stock binary was unchanged.

For offline verification, extract profiles.tar.gz (SHA-256 a76b5f059f0b6e5ee733a36b4439cf1af983639c1ba4e0668d8ae06b54494f10) and the [M2 raw archive](../../m2/avl-evidence.tar.gz) separately. In each profile directory and then the corresponding M2 stock directory, run sha256sum -c with the absolute path of that profile's outputs.sha256. Compare commands.txt between the directories. The native timing and component records are in time.txt and stderr.txt.

For a new measurement copy airplane.avl, all airplane.avl.af* files and commands.txt from the corresponding M2 stock directory into an empty working directory. Set PROFILE to the verified instrumented AVL executable, use one thread each for OMP, MKL and OpenBLAS and run the command below once per state.

    /usr/bin/time -v -o time.txt taskset -c 16 "$PROFILE" airplane.avl < commands.txt > stdout.txt 2> stderr.txt
