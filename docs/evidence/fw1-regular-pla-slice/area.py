
import sys, json
from OCP.STEPControl import STEPControl_Reader
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_FACE
from OCP.TopoDS import TopoDS
from OCP.BRep import BRep_Tool
from OCP.TopLoc import TopLoc_Location
from shapely.geometry import Polygon, box
from shapely.ops import unary_union
f = sys.argv[1]; ax = sys.argv[2]  # projection plane e.g. 'xz'
cuts = json.loads(sys.argv[3]) if len(sys.argv) > 3 else []
r=STEPControl_Reader(); r.ReadFile(f); r.TransferRoots(); s=r.OneShape()
BRepMesh_IncrementalMesh(s, 0.25, False, 0.5, True)
idx = {'x':0,'y':1,'z':2}; a,b = idx[ax[0]], idx[ax[1]]
tris=[]
e=TopExp_Explorer(s, TopAbs_FACE)
while e.More():
    fc=TopoDS.Face(e.Current()); loc=TopLoc_Location()
    t=BRep_Tool.Triangulation_s(fc, loc)
    if t is not None:
        tr=loc.Transformation()
        P=[t.Node(i).Transformed(tr) for i in range(1,t.NbNodes()+1)]
        P=[(p.X(),p.Y(),p.Z()) for p in P]
        for k in range(1,t.NbTriangles()+1):
            i,j,l=t.Triangle(k).Get()
            pg=Polygon([(P[i-1][a],P[i-1][b]),(P[j-1][a],P[j-1][b]),(P[l-1][a],P[l-1][b])])
            if pg.area>1e-9: tris.append(pg.buffer(1e-6))
    e.Next()
U=unary_union(tris)
out={'total_mm2':U.area}
for lo,hi in cuts:
    out[f'{lo}..{hi}']=U.intersection(box(lo,-1e4,hi,1e4) if a==0 else box(-1e4,lo,1e4,hi)).area
print(json.dumps(out))
