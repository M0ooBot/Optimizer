# Pre-amendment polar preparation

The initial cold polar matrix ran in WSL on 14 December 2026, 02:40:47–02:42:36 EST, before the revised geometry gate. It took 112.1 s from module start, with 2.88 s for imports, 0.35 s to prepare inputs, 100.04 s for eight XFOIL workers, 0.74 s for the NeuralFoil queries and 8.08 s to write and archive. Sampled peak process-tree RSS was 508.6 MB. Each math pool was limited to one thread. XFOIL was the exact original 6.99 binary (SHA-256 `28cb7ffa81ba30fe372d6f6a83f35a0c95df0b9ea119d4ba22d55d5f4da042bd`). Python 3.12.14 used AeroSandbox 4.2.10, NeuralFoil 0.3.3, NumPy 2.4.6, SciPy 1.18.0, Numba 0.66.0 and the pinned VSM source at `a2a91cb02c05cef4c0201dfe2a666eba8e941f0f`.

The preparation output is preserved in WSL scratch at `/tmp/fw-study1-sections-cold`. It was set aside without aerodynamic evaluation, physical scoring or a coupled B19 run. The post-gate matrix was generated from fresh inputs.
