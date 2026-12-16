"""Three synthetic envelope models. Dimensions here and in STEP are millimetres."""
from pathlib import Path
import json, math, hashlib
from OCP.gp import gp_Pnt, gp_Dir, gp_Ax2
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRep import BRep_Builder
from OCP.TopoDS import TopoDS_Compound
from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs
from OCP.IFSelect import IFSelect_RetDone
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepBndLib import BRepBndLib
from OCP.Bnd import Bnd_Box
out=Path(__file__).resolve().parent/'fixtures'
out.mkdir(exist_ok=True)
def model(code,k,motor):
    b=BRep_Builder()
    group=TopoDS_Compound()
    b.MakeCompound(group)
    def put(shape):
        assert BRepCheck_Analyzer(shape).IsValid()
        b.Add(group,shape)
    def point(x,y,z):
        return gp_Pnt(k*x,k*y,k*z)
    def box(x,y,z,l,w,h):
        return BRepPrimAPI_MakeBox(point(x,y,z),k*l,k*w,k*h).Shape()
    def cyl(x,y,z,r,l,d=(1,0,0)):
        return BRepPrimAPI_MakeCylinder(gp_Ax2(point(x,y,z),gp_Dir(*d)),k*r,k*l).Shape()
    def cut(shape,tool):
        return BRepAlgoAPI_Cut(shape,tool).Shape()
    Z=(0,0,1)
    # Plinth, drilled anchor holes and two support feet.
    base=box(0,-160,0,760+motor,320,28)
    for x in (32,728+motor):
        for y in (-132,132):base=cut(base,cyl(x,y,-1,9,30,Z))
    put(base)
    put(box(86,-91,28,116,182,58))
    put(box(409,-87,28,249+motor,174,79))
    # Cast casing, suction neck, inlet flange with eight bolt holes.
    put(cut(cyl(78,0,190,128,122),cyl(77,0,190,42,100)))
    put(cut(cyl(5,0,190,56,73),cyl(4,0,190,42,75)))
    flange=cut(cyl(-10,0,190,92,17),cyl(-11,0,190,42,19))
    for i in range(8):
        a=math.pi*i/4
        flange=cut(flange,cyl(-11,73*math.cos(a),190+73*math.sin(a),7,19))
    put(flange)
    # Upper discharge and drilled flange.
    put(cut(cyl(138,0,305,43,69,Z),cyl(138,0,304,31,71,Z)))
    flange=cut(cyl(138,0,374,76,16,Z),cyl(138,0,373,31,18,Z))
    for i in range(4):
        a=math.pi*(i+.5)/2
        flange=cut(flange,cyl(138+59*math.cos(a),59*math.sin(a),373,7,18,Z))
    put(flange)
    # Bearing housing, coupling, motor and cooling fins.
    put(cyl(200,0,190,80,40))
    put(cyl(240,0,190,34,128))
    put(cyl(275,0,190,51,58))
    put(cyl(368,0,190,86,32))
    put(cyl(400,0,190,101,274+motor))
    put(cyl(674+motor,0,190,105,58))
    put(box(466,-44,288,100,88,37))
    for i in range(16):
        a=math.pi*i/8
        put(cyl(416,103*math.cos(a),190+103*math.sin(a),6,243+motor))
    bounds=Bnd_Box()
    BRepBndLib.AddOptimal_s(group,bounds,False,False)
    v=bounds.Get()
    dims=[round(v[i+3]-v[i],6) for i in range(3)]
    expected=[round(d*k,6) for d in (770+motor,320,390)]
    assert dims==expected,(dims,expected)
    f=out/(code+'.step')
    writer=STEPControl_Writer()
    assert writer.Transfer(group,STEPControl_AsIs)==IFSelect_RetDone
    assert writer.Write(str(f))==IFSelect_RetDone
    return dict(code=code,xyz_mm=dims,sha256=hashlib.sha256(f.read_bytes()).hexdigest())
spec=[model('NA-100',1,0),model('NA-160',1.18,50),model('NA-250',1.38,100)]
(out/'dimensions.json').write_text(json.dumps(spec,indent=2)+'\n')
print(spec)
