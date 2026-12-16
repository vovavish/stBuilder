"""Control documents for NA-100. Geometry in millimetres, no hydraulic calculation."""
from pathlib import Path
import json,hashlib
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from pypdf import PdfReader
root=Path(__file__).resolve().parent
d=root/'fixtures'
d.mkdir(exist_ok=True)
source=root.parent/'step'/'fixtures'
ref=json.loads((source/'dimensions.json').read_text())[0]
assert ref['xyz_mm']==[770,320,390] and hashlib.sha256((source/'NA-100.step').read_bytes()).hexdigest()==ref['sha256']
# Orthographic envelope, side view. Four mounting holes shown on plan.
lines=[]
def rect(x,y,w,h):
    pts=[(x,y),(x+w,y),(x+w,y+h),(x,y+h),(x,y)]
    lines.extend(zip(pts,pts[1:]))
for dims in [(0,0,760,28),(86,28,116,58),(409,28,249,79),(78,62,122,256),(5,134,73,112),(-10,98,17,184),(95,318,86,56),(62,374,152,16),(200,110,40,160),(240,156,128,68),(275,139,58,102),(368,104,32,172),(400,89,274,202),(674,85,58,210),(466,288,100,37)]:
    rect(*dims)
for y in (100,117,150,190,230,263,280):lines.append(((416,y),(659,y)))
side=list(lines)
rect(0,-470,760,320)
rect(78,-438,122,256)
rect(400,-411,274,202)
rect(674,-415,58,210)
rect(200,-344,200,68)
rect(5,-366,73,112)
rect(-10,-402,17,184)
circles=[(x,y,9) for x in (32,728) for y in (-442,-178)]+[(138,-310,76),(138,-310,31)]
pairs=[(0,'SECTION'),(2,'HEADER'),(9,'$ACADVER'),(1,'AC1009'),(0,'ENDSEC'),(0,'SECTION'),(2,'ENTITIES')]
for (x,y),(a,b) in lines:
    pairs.extend([(0,'LINE'),(8,'0'),(10,x),(20,y),(30,0),(11,a),(21,b),(31,0)])
for x,y,r in circles:pairs.extend([(0,'CIRCLE'),(8,'0'),(10,x),(20,y),(30,0),(40,r)])
for x,y,t in [(0,433,'NA-100   L 770 x W 320 x H 390 mm'),(0,-83,'SIDE VIEW'),(0,-530,'TOP VIEW   4 x D18')]:
    pairs.extend([(0,'TEXT'),(8,'0'),(10,x),(20,y),(30,0),(40,23),(1,t)])
pairs.extend([(0,'ENDSEC'),(0,'EOF')])
(d/'NA-100.dxf').write_bytes(''.join(f'{k}\r\n{v}\r\n' for k,v in pairs).encode('ascii'))
for n,file in [('Main','arial.ttf'),('Bold','arialbd.ttf')]:pdfmetrics.registerFont(TTFont(n,'C:/Windows/Fonts/'+file))
for rev,q in [('A',100),('B',105)]:
    f=d/f'NA-100-{rev}.pdf'
    c=Canvas(str(f),pagesize=A4,invariant=1)
    c.setTitle(f'NA-100 · Контрольный паспорт · {rev}')
    c.setAuthor('stBuilder')
    ink='#162f43'
    teal='#0c7078'
    def txt(x,y,s,size=11,bold=False,col=ink):
        c.setFillColor(HexColor(col));c.setFont('Bold' if bold else 'Main',size);c.drawString(x,y,s)
    def rule(y):
        c.setStrokeColor(HexColor('#cedae0'));c.setLineWidth(.7);c.line(44,y,551,y)
    txt(44,787,'ИНЖЕНЕРНЫЕ ДАННЫЕ     /     КОНТРОЛЬНЫЙ ПАСПОРТ',10,True,teal)
    txt(449,787,'РЕДАКЦИЯ   '+rev,10,True,teal)
    rule(768)
    txt(44,719,'Насосный агрегат NA-100',28,True)
    txt(44,692,'Габаритная модель для проверки обмена между PDM и сайтом',12)
    c.setFillColor(HexColor('#eff5f6'));c.roundRect(44,415,507,248,10,fill=1,stroke=0)
    c.setStrokeColor(HexColor(teal));c.setLineWidth(1.15)
    for (x,y),(a,b) in side:c.line(103+x*.52,445+y*.52,103+a*.52,445+b*.52)
    txt(60,426,'Вид сбоку  /  Условный контур',9,False,teal)
    txt(44,374,'Параметры изделия',16,True)
    for i,(a,b) in enumerate([('Длина × ширина × высота','770 × 320 × 390 мм'),('Крепёжные отверстия','4 отв. Ø 18 мм'),('Подача для проверки обновления',f'{q} м³/ч'),('Модель и габаритная схема','NA-100.step  /  NA-100.dxf')]):
        y=337-i*40
        txt(44,y,a,11);txt(350,y,b,11,True);rule(y-13)
    txt(44,154,'Назначение комплекта',12,True,teal)
    txt(44,131,'Значение подачи задано для проверки смены редакции. Геометрия в обеих',10.5)
    txt(44,114,'редакциях одинакова. Комплект не предназначен для изготовления и подбора насоса.',10.5)
    rule(81);txt(44,56,'stBuilder   /   NA-100',10,True,teal);txt(482,56,'Лист 1 из 1',10)
    c.save()
    t=PdfReader(f).pages[0].extract_text()
    assert '770 × 320 × 390' in t and str(q)+' м³/ч' in t
    print(f.name,len(t),f.stat().st_size)
