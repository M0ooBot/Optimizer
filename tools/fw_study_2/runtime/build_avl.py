"""Build one study AVL binary with selectable optimized CPU and cuBLAS products."""

import argparse
from pathlib import Path
import shutil
import subprocess
import tarfile

from .development import digest


SOURCE_SHA256 = "0b588ecea9222f5b625d0af0c87ae31daf3cdba1532cf0bbb36f93d6e854849b"
OPENBLAS_SHA256 = "be2e7d119279836105e0361be92c78dbcd8a6e7357e74339bdbb32a5195ee35e"
PACK = """
      INTEGER NCOL, NC, COL
      REAL R(NVOR,1+NUMAX+NCONTROL+NDESIGN)
      REAL C(3,NVOR,1+NUMAX+NCONTROL+NDESIGN)
      REAL V(3,NVOR,1+NUMAX+NCONTROL+NDESIGN)
C
      NCOL = 1+NUMAX+NCONTROL+NDESIGN
      R(:,1) = GAM(1:NVOR)
      DO NC = 1, NUMAX
        R(:,1+NC) = GAM_U(1:NVOR,NC)
      ENDDO
      DO NC = 1, NCONTROL
        R(:,1+NUMAX+NC) = GAM_D(1:NVOR,NC)
      ENDDO
      DO NC = 1, NDESIGN
        R(:,1+NUMAX+NCONTROL+NC) = GAM_G(1:NVOR,NC)
      ENDDO
      CALL STUDY2_VELSUM(NVMAX,NVOR,NCOL,WC_GAM,WV_GAM,R,C,V)
C
      DO I = 1, NVOR
        DO K = 1, 3
          VC(K,I) = C(K,I,1)
          VV(K,I) = V(K,I,1)
          DO N = 1, NUMAX
            VC_U(K,I,N) = C(K,I,1+N)
            VV_U(K,I,N) = V(K,I,1+N)
          ENDDO
          DO N = 1, NCONTROL
            COL = 1+NUMAX+N
            VC_D(K,I,N) = C(K,I,COL)
            VV_D(K,I,N) = V(K,I,COL)
          ENDDO
          DO N = 1, NDESIGN
            COL = 1+NUMAX+NCONTROL+N
            VC_G(K,I,N) = C(K,I,COL)
            VV_G(K,I,N) = V(K,I,COL)
          ENDDO
"""


def instrument(text):
    for boundary in ("       LAIC = .TRUE.", "       LVEL = .TRUE."):
        if text.count(boundary) != 1:
            raise ValueError(f"Expected one rebuild boundary at {boundary}")
        text = text.replace(boundary, "       CALL STUDY2_MATRIX_CHANGED\n" + boundary)
    subroutine = text.index("      SUBROUTINE VELSUM\n")
    first_loop = text.index("\n      DO I = 1, NVOR", subroutine)
    body = text.index("C--- velocity contribution from body sources and doublets", first_loop)
    return text[:first_loop] + PACK + text[body:]


def build(source, output, openblas):
    if digest(source) != SOURCE_SHA256 or digest(openblas) != OPENBLAS_SHA256:
        raise ValueError("AVL source or OpenBLAS library differs from the pinned inputs")
    output.mkdir()
    with tarfile.open(source) as archive:
        archive.extractall(output, filter="data")
    upstream = output / "AVL3.52rel09032025"
    setup = upstream / "src/asetup.f"
    setup.write_text(instrument(setup.read_text()))
    bin_dir = upstream / "bin"
    companion = Path(__file__).with_name("velocity.c")
    subprocess.run(["gcc", "-O3", "-Wall", "-Wextra", "-Werror", "-c", str(companion),
                    "-o", "velocity.o"], cwd=bin_dir, check=True)
    for directory, makefile, extra in (
        ("plotlib", "Makefile", ("gfortranDP",)),
        ("eispack", "Makefile.gfortran", ()),
    ):
        subprocess.run(["make", "-f", makefile, "FC=gfortran-16", *extra], cwd=upstream / directory, check=True)
    # Keep the original link line and add only the study object and explicit pinned library location.
    make = bin_dir / "Makefile.gfortranDP-openblas"
    build_rules = make.read_text()
    build_rules = build_rules.replace("$(ALIBS) $(MLIBSYS)", "velocity.o $(ALIBS) $(MLIBSYS)")
    make.with_name("Makefile.study2").write_text(build_rules)
    subprocess.run(["make", "-f", "Makefile.study2", "FC=gfortran-16",
                    "OPT=-O3 -fomit-frame-pointer", "PDFLIB=", f"ALIBS={openblas}",
                    f"MLIBSYS=-Wl,-rpath,{openblas.parent} -ldl", "avl"], cwd=bin_dir, check=True)
    shutil.copyfile(bin_dir / "avl", output / "avl-study2")
    (output / "avl-study2").chmod(0o755)
    print(f"{digest(output / 'avl-study2')}  {output / 'avl-study2'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=lambda value: Path(value).resolve(strict=True))
    parser.add_argument("output", type=lambda value: Path(value).resolve())
    parser.add_argument("openblas", type=lambda value: Path(value).resolve(strict=True))
    args = parser.parse_args()
    build(args.source, args.output, args.openblas)

