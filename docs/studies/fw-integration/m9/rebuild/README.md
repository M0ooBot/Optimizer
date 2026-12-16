# M9 AVL 3.52 rebuild

Two clean builds reproduced installed stock AVL byte for byte. Both rebuilt VELSUM executables matched the historical M5 ELF after masking the embedded source path and GNU build ID. These checks establish executable provenance for the M9 numerical and timing trials. The builds invoked no AVL solver processes. [Build evidence](rebuild-evidence.json) · [M5 protocol](../../m5-follow-up/native/protocol.md)

| Executable | SHA-256 |
| --- | --- |
| Installed stock, archived stock, and both clean stock builds | `fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a` |
| First VELSUM rebuild, handed to equivalence | `8ed4e54477d2a28cbcbb85b7a07ba660e1f950bdbcff127550a7df54bd7accab` |
| Second VELSUM rebuild | `f7838f623d3c5ffe8e505f77218a03d0aba1318bf03de788d4a712eb327bbc35` |
| Historical M5 VELSUM | `d447a86d1cfeda671a76523477fd2034b241d58393d36061deacf54ff455ebba` |
| VELSUM after masking the two recorded ranges, all three builds | `e399d46777a3ceb52c26632b943c581b18d61ede7685391c882ae080c3647eea` |

Sol performed the rebuild as a separate M9 operator on the same WSL2 host. Each run started with a fresh extraction of the pinned upstream source. All 36 stock object files and both static libraries matched the individual hashes in M5. The upstream archive ships a prebuilt `avl_heap_inc.mod`. Each clean build excluded that file and generated its own module from `avl_heap_inc.f90`. The only AVL source edit was the archived VELSUM diff in `asetup.f`. The release, compiler and patch checks run before the rebuilt binaries are eligible for handoff. [M2 source and build kit](../../m2/avl-evidence.tar.gz) · [M5 patch and link inventory](../../m5-follow-up/native/velocity-evidence.tar.gz)

The raw VELSUM digest depends on the path used when compiling Fortran runtime diagnostics into `asetup.o`. The recipe uses a distinct private 47-byte path for each run. Comparing either executable directly with M5 found 20 changed bytes inside that path and 20 changed bytes in the GNU build ID. The two M9 executables differ in one path byte and 19 GNU build-ID bytes. The script computes the masked digest in memory and leaves the ELF files intact. Bind performance evidence to an actual raw digest.

## Toolchain

The archived stock objects identify Ubuntu GNU Fortran package `16-20260322-1ubuntu1` in their ELF compiler comments. M5 compiled the patched object with `16-20260322-1ubuntu1.1` and linked it alongside the original stock objects. Both versions report GCC revision `r16-8246-g569ace1fa50`. The two stock builds used the original package for the Fortran compiler, linker driver, and GCC startup objects. VELSUM used the M5 package and substituted `asetup.o` at its historical position in the link command. The C plotting object used GCC `15.2.0-16ubuntu1`. Both arms kept the bundled LAPACK and used the same runtime library files. The host had binutils `2.46-3ubuntu2.2`. The M2 toolchain snapshot says `2.46-3ubuntu2.1` and records GNU Fortran as of that later snapshot, while the original stock ELF compiler comment records the compiler that produced it. [M2 build kit](../../m2/avl-evidence.tar.gz) · [Build evidence](rebuild-evidence.json)

The WSL host supplied the four authenticated Ubuntu `resolute/universe` packages from its local APT cache. The operator verified each cached file against the SHA-256 from the local authenticated APT index before extraction. The isolated directory occupied 276 MiB. The recipe extracts `collect2` and `liblto_plugin.so` from `gcc-16-x86-64-linux-gnu` and obtains `crtbeginS.o` and `crtendS.o` from `libgcc-16-dev`. Its private linker search paths use those startup objects and resolve the dynamic Fortran runtime to the same system file as the installed and historical M5 arms. The system package state, tools, source archives, and installed stock executable were left in place. [Package hashes](stock-packages.sha256)

The command lists come from the pinned portable M2 logs. The portable `avl.log` has its private paths redacted and its digest differs from the original log in M5 build metadata. The rebuild extracts only the original commands from the portable logs and explicitly checks stock and M5 link order. Warnings and full compiler output stay in each private run's `compiler.log`. The public evidence records those log hashes, the ordered arguments, all link-input and runtime hashes, and the CPU feature list.

## Recipe provenance

Each retained compiler transcript contains the same 59 commands as the published recipe after expanding the private path labels. This includes the original stock compiler and linker commands, the frozen patch application, and the M5 compiler and linker commands. Both executed source trees used LF line endings. The stock `asetup.f` SHA-256 was `88b7caee259879b034a4043e53a56130c987715e40288013d418e572a364d1bf` and the VELSUM `asetup.f` SHA-256 was `4ccbb287a3864e7da5c35227814bb6d86ffe4cdf8323e8d6454affc50fc3f1a1`.

After the two recorded builds, the published Python recipe added an explicit check of the stock executable embedded in the M2 archive and checked the private link-time Fortran runtime symlink before compiling. It also tightened the stock output gate from matching after the GNU build ID was masked to matching the entire pinned executable. This stronger check passes on both retained stock outputs. The final recipe passed read-only preflight. It kept the executed compiler commands, inputs, and runtime selection. A third compile was outside the reserved window and did not run. The package staging script records the same authenticated package extraction and private symlink steps used to prepare the executed builds.

| LF file or revision | SHA-256 |
| --- | --- |
| Published `rebuild.py` | `d0f9742078396e19fc6216b9eca55260f4c2f2bac3cebece49a296e7502c49c0` |
| Reconstructed run-time `rebuild.py` after reversing the documented checks | `8f5f1e74f34860421e90ff4d4e70922e1394ecc46e1c4d8c10a2524130b599a8` |
| Published `stage-stock-toolchain.sh` | `f53eb3de85ab7a45ad12813fb4dde898a192e067eeaab38028b701b0541e9942` |

The run-time Python digest is a later reconstruction. The build logs supply the contemporaneous record of the executed commands. [Build evidence](rebuild-evidence.json)

## Repeat on WSL Ubuntu

Use Python 3.12 or later and the recorded host packages. Work from a fresh checkout containing the M2 and M5 archives. Set `package_dir` to the directory containing the four `.deb` files. If sourcing the files from an authenticated APT cache, `apt-cache show PACKAGE=16-20260322-1ubuntu1` supplies the package filename and expected SHA-256. The staging command also checks the checked-in digests before extracting. It requires no installation privileges.

```sh
recipe=docs/studies/fw-integration/m9/rebuild
package_dir=/var/cache/apt/archives
toolchain_dir="$HOME/fw-m9-original-gcc"
installed_avl="$HOME/.local/bin/avl"
cpu=16
bash "$recipe/stage-stock-toolchain.sh" "$package_dir" "$toolchain_dir"
python3 "$recipe/rebuild.py" --installed "$installed_avl" --stock-toolchain "$toolchain_dir" --preflight
taskset -c "$cpu" python3 "$recipe/rebuild.py" --installed "$installed_avl" \
  --stock-toolchain "$toolchain_dir" --output "$HOME/fw-m9-native-1"
taskset -c "$cpu" python3 "$recipe/rebuild.py" --installed "$installed_avl" \
  --stock-toolchain "$toolchain_dir" --output "$HOME/fw-m9-native-2"
```

Use new output directories on the WSL filesystem outside the checkout, with enough room in the path for a 47-byte absolute source name. Set `cpu` to the reserved logical processor on the build host. Each successful directory contains `stock/avl`, `velocity/avl`, `velocity/asetup.f`, and its own `rebuild-evidence.json`. Fixed package and archive hashes, exact stock ELF identity and the masked M5 velocity ELF identity are required by the recipe. A different private directory can produce a different raw VELSUM hash. Qualification uses the stock and velocity hashes from the rebuilt pair it actually runs.

## Recorded attempts

The first source check stopped on the upstream prebuilt module without compiling. A compile begun before the reservation was confirmed used the current Fortran package for the stock sources. It stopped at the link-input digest gate and was excluded. An archived-stock relink using the current driver also produced a different executable. In both cases, bytes from the end of the build-ID note through the end of `.data` matched stock. Their compiler comments differed, and the mixed relink moved the section headers. The extra compiler comment in the mixed relink came from the newer GCC startup objects. Its main stock link inputs already matched.

The first private original compiler attempt reached the linker and identified the missing plugin. A second private attempt silently selected static libgfortran because its packaged shared-library symlink lacked a destination in the extracted directory. Its ELF and dependency set failed verification. The successful recipe connects that private symlink to the system runtime and verifies the shared object before compilation. The successful builds ran on reserved WSL CPU 16 from 07:57:56 to 07:58:16 UTC on 16 December 2026. The rejected attempts and full build logs remain in private scratch. [Build evidence](rebuild-evidence.json)
