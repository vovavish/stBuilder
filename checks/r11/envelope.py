"""Optional CAD rebuild with cadquery-ocp-novtk 7.9.3.1.1. Use the checked-in STEP for replication."""
from pathlib import Path
from OCP.gp import gp_Pnt, gp_Dir, gp_Ax2
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.BRep import BRep_Builder
from OCP.TopoDS import TopoDS_Compound
from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs
from OCP.IFSelect import IFSelect_RetDone
import re, sys
out = Path(sys.argv[1])
b, group = BRep_Builder(), TopoDS_Compound()
b.MakeCompound(group)
b.Add(group, BRepPrimAPI_MakeBox(770,320,40).Shape())
for x, radius, length in [(40,145,230),(270,42,90),(360,110,380)]:
    axis = gp_Ax2(gp_Pnt(x,160,185),gp_Dir(1,0,0))
    b.Add(group,BRepPrimAPI_MakeCylinder(axis,radius,length).Shape())
writer = STEPControl_Writer()
assert writer.Transfer(group,STEPControl_AsIs)==IFSelect_RetDone
assert writer.Write(str(out))==IFSelect_RetDone
data = out.read_bytes()
out.write_bytes(re.sub(rb'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d',b'2026-12-17T00:00:00',data))
