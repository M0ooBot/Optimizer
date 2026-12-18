"""Check control response and sensitivity to the width of the two hinge transitions."""
import sys
from pathlib import Path
import json
import numpy as np
import run

base = run.shape


def narrow(study, pitch):
    g = base(study,pitch)
    neutral = base(study,0)
    # Place an undeflected interpolated section 2 mm beyond each hinge end.
    y = g.le[:,1]
    for i,delta in [(141,.002),(131,-.002)]:
        station = y[run.IDS.index(i)]+delta
        le, te, profiles = neutral.sample([station])
        idx = np.searchsorted(g.le[:,1],station)
        for key, value in [("le",le),("te",te),("profiles",profiles)]:
            object.__setattr__(g,key,np.insert(getattr(g,key),idx,value[0],axis=0))
    vec = g.te-g.le
    object.__setattr__(g,"chord",np.linalg.norm(vec,axis=1))
    object.__setattr__(g,"twist",np.degrees(np.arctan2(-vec[:,2],vec[:,0])))
    return g


run.root = root = Path(sys.argv[1]).resolve()
_, run.study, model = run.load_study(root/"frozen")
run.launch, states = run.cases()
run.fp.RHO,run.fp.MASS = run.launch["rho"],run.launch["mass_kg"]
run.fp.NU = model.atmosphere.mu/run.fp.RHO
for v,state in states.items():
    fine = run.read(root/f"v{v}-g48.json")
    angle = fine["direct"]["samples"][0]["alpha"]
    run.shape = base
    neutral = run.solve(root/f"neutral-{v}",(48,8),v,0,(angle,angle,1))
    (root/f"neutral-{v}.json").write_text(json.dumps(neutral,indent=2))
    run.shape = narrow
    run.match(v,state,(48,8),f"tight-{v}")
