"""Inspect native A/B representations of both locked S8036 geometries without aero runs."""

from argparse import ArgumentParser
from pathlib import Path
import json

import numpy as np

from tools.fw_study_1.fx_geometry.audit import inspect_ll, polar_shape, section_metrics
from tools.fw_study_1.fx_geometry.avl_wsl import localize_airfoil_paths
from tools.aero29.baseline import solvers
from tools.fw_study_1b.compare.core import write_csv

from .s8036_native import GEOMETRIES, LEGACY, TAPERS, setup


def audit(out):
    out.mkdir(parents=True, exist_ok=False)
    mapping = json.loads((LEGACY/"geometry.json").read_text(encoding="utf-8"))
    coords = np.asarray(mapping["section_data"]["uiuc_coordinates"])
    sections, stations, geometries = [], [], []
    for taper in TAPERS:
        nominal, _, _, _ = setup(taper, "nominal")
        for variant in GEOMETRIES:
            model, air, mean, _ = setup(taper, variant)
            wing, ref = model.wings[0], (0.,0.,0.)
            spans = np.array([x.xyz_le[1] for x in wing.xsecs])
            chords = np.array([x.chord for x in wing.xsecs])
            root, tip = chords
            geometries.append(dict(taper=taper, geometry_variant=variant, root_chord_m=root, tip_chord_m=tip,
                                  root_chord_delta_m=root-nominal.wings[0].xsecs[0].chord,
                                  tip_chord_delta_m=tip-nominal.wings[0].xsecs[-1].chord,
                                  projected_geometry_area_m2=float(2*np.trapezoid(chords,x=spans)),
                                  s_ref_m2=model.s_ref,c_ref_m=model.c_ref,b_ref_m=model.b_ref,
                                  nominal_reynolds_chord_m=mean,quarter_chord_x_m=0.,twist_deg=0.))
            ll = inspect_ll(model,ref)
            ll_foil, _, _ = polar_shape(ll.airfoils[0])
            avl = solvers._avl_analysis(None,model,1.,air,0.,0.,ref,Path("avl"))
            edges, _ = solvers._avl_geometry(avl,12,96)
            folder = out/f"avl-{taper:g}-{variant}"
            folder.mkdir()
            deck = folder/"wing.avl"
            deck.write_text(avl.write_avl(deck),encoding="utf-8")
            localize_airfoil_paths(deck)
            afil = np.loadtxt(folder/"wing.avl.af0",skiprows=1)
            if not np.allclose(afil,np.loadtxt(folder/"wing.avl.af1",skiprows=1),atol=0.,rtol=0.):
                raise ValueError("Unexpected S8036 span section difference")
            for name, profile in (("UIUC coordinates",coords),("LL NeuralFoil fit",ll_foil),("AVL emitted AFIL",afil)):
                for where,chord in (("root",root),("tip",tip)):
                    sections.append(dict(taper=taper,geometry_variant=variant,representation=name,section=where,
                                         **section_metrics(profile,chord)))
            for y,x,z,chord in zip(ll.vortex_centers[:,1],ll.vortex_centers[:,0],ll.vortex_centers[:,2],
                                    ll.chords,strict=True):
                delta=chord-np.interp(abs(y),spans,chords)
                stations.append(dict(taper=taper,geometry_variant=variant,solver="LL",y_m=y,
                                     quarter_chord_x_m=x,quarter_chord_z_m=z,chord_m=chord,chord_delta_m=delta))
            for edge in edges:
                le=edge.mean(axis=0)
                y=le[1]
                chord=np.interp(abs(y),spans,chords)
                stations.append(dict(taper=taper,geometry_variant=variant,solver="AVL submitted",
                                     y_m=y,quarter_chord_x_m=le[0]+.25*chord,quarter_chord_z_m=le[2],
                                     chord_m=chord,chord_delta_m=0.))
    write_csv(out/"geometries.csv",geometries)
    write_csv(out/"native-stations.csv",stations)
    write_csv(out/"native-section-metrics.csv",sections)


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    audit(parser.parse_args().output.resolve())


if __name__ == "__main__":
    main()
