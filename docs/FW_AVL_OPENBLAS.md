# Optional AVL 3.52 OpenBLAS build

On the test device, WSL has a private AVL build at `~/opt/avl-3.52-openblas-o3`. Select its measured ELF directly for one server process from the repository root. The library setting resolves the staged OpenBLAS and the Optimizer's compute budget caps each native solve to one thread.

```sh
avl_opt="$HOME/opt/avl-3.52-openblas-o3"
PATH="$avl_opt/elf-bin:$PATH" LD_LIBRARY_PATH="$avl_opt/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" \
  uv run --extra mcp --extra cad python -m planeopt.mvp_server \
  --designs-root designs --catalog data/catalog
```

The default AVL executable and the locked benchmark binaries remain separate. The server records the AVL 3.52 banner for both builds. Record the executable and library digests with any comparison that changes builds. For standalone use, `~/opt/avl-3.52-openblas-o3/bin/avl` wraps the same ELF with the library path and single-thread settings.

## Reproduce the build on the test device

The build used `gfortran-16`, GNU Make and the existing double-precision AVL plotting and EISPACK archives. Extract the original release and Ubuntu's pthread OpenBLAS packages into a private build directory. The package download and extraction do not install system packages.

```sh
base="$HOME/fw0-avl-build"
work=$(mktemp -d)
mkdir "$work/packages" "$work/libroot"
(cd "$work/packages" && apt-get download \
  libopenblas-pthread-dev=0.3.32+ds-5 libopenblas0-pthread=0.3.32+ds-5)
for deb in "$work"/packages/*.deb; do dpkg-deb -x "$deb" "$work/libroot"; done
tar --warning=no-unknown-keyword -xzf "$base/avl3.52.tgz" -C "$work"
tree="$work/AVL3.52rel09032025"
libdir="$work/libroot/usr/lib/x86_64-linux-gnu/openblas-pthread"
cp "$base/AVL3.52rel09032025/plotlib/libPlt_gDP.a" "$tree/plotlib/"
cp "$base/AVL3.52rel09032025/eispack/libeispack.a" "$tree/eispack/"
make -j1 -C "$tree/bin" -f Makefile.gfortranDP-openblas \
  FC=gfortran-16 PDFLIB= OPT='-O3 -fomit-frame-pointer' \
  MLIBSYS="-L$libdir -lopenblas -Wl,-rpath,$libdir" avl
```

Use `OPT='-O -fomit-frame-pointer'` in a fresh extraction for the OpenBLAS comparison build. The executable digest changes with the embedded build-directory path. The installed wrapper points to the exact measured executable and resolves the staged library even if the original temporary build directory is removed.

| Artifact | SHA-256 |
|---|---|
| MIT AVL 3.52 source archive | `0b588ecea9222f5b625d0af0c87ae31daf3cdba1532cf0bbb36f93d6e854849b` |
| Plotting archive `libPlt_gDP.a` | `6748cdf578df8ff55da03ad807ffe16a2526771e0d9e78e40a857ad83cad8134` |
| EISPACK archive `libeispack.a` | `dc845ac3a31b5e7831f4a15a92fc0c66978cb414c34cdbbf81a80c471ae1b6b3` |
| Ubuntu OpenBLAS pthread development package | `c24b957faed5ab0ef965f858bc38c3016d5937df6398e27f1883d2318b26a191` |
| Ubuntu OpenBLAS pthread runtime package | `50b0ff9cf93ead2cee575807f77c3a534efb4fe5083f17a05c66e64964c1dd48` |
| Staged `libopenblas.so.0` | `be2e7d119279836105e0361be92c78dbcd8a6e7357e74339bdbb32a5195ee35e` |
| Default bundled-LAPACK AVL | `fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a` |
| OpenBLAS AVL with upstream `-O` | `2da0d9e5a9a6df5d02b9eb0da9ae712b804ab4b1b47ac876148e8c73c906857f` |
| Staged optional OpenBLAS AVL with `-O3` | `c9dc0d4116c7d4bc57af9edeadc9f0880b1b725e4c7c82d640ba2ebc26752e88` |

AVL source carries GPL-2.0-or-later. OpenBLAS upstream uses BSD-3-Clause and Ubuntu's package copyright file lists component notices. Keep the optional binary local. Before redistributing a build, preserve the notices and satisfy the applicable corresponding-source and license requirements. The local `provenance/` directory has the source archive, OpenBLAS copyright, build log, hashes and probe outputs. [MIT AVL source and documentation](https://web.mit.edu/drela/Public/web/avl/) · [OpenBLAS licensing](https://github.com/OpenMathLib/OpenBLAS/blob/develop/LICENSE)

## Verification and timing

Eight production-driver states on the frozen archived A and compact lattices used fixed angle and pitch, matched-CL/Cm trim, and both signs of matched-CL body helix. The tests alternated build order at nice level 15 on one logical CPU of the same WSL device. All 15 checked outputs matched exactly at AVL's output precision, including body roll moment and rate, trim and roll commands, and the pitch and roll derivatives. The compact W5 points at ±0.07 and approximately ±4.49345° differential produced body `Cl = 0`. A follow-up used A's same geometry at diagnostic CG and directly verified opposite approximately ±5.9959° differential commands at ±0.07, with body `Cl = 0` on both the default and optional build. Process inspection in the service's standard compute scope observed the direct ELF using the staged library and one OS thread. The scope set OpenBLAS and OpenMP limits to 1 even with inherited limits of 7 and no wrapper.

| Four states per fixture | Default median | OpenBLAS `-O` median | OpenBLAS `-O3` median |
|---|---:|---:|---:|
| Archived A geometry | 3.621 s | 1.979 s | 1.697 s |
| Compact geometry | 0.575 s | 0.416 s | 0.296 s |
| Eight-state total | 17.362 s | 12.027 s | 7.887 s |

The `-O3` build gave a 2.20× speedup across these solver calls. The single-core sample ran while other locked checks used the device. The results cover solver calls only. Use separate saved runs with frozen inputs and compare all required evidence before substituting another binary in a benchmark.
