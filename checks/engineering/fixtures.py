"""Build the additional bounding drawings and matching synthetic passports."""
from pathlib import Path
import json
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.pagesizes import A4
root=Path(__file__).resolve().parent
out=root/'fixtures'
out.mkdir(exist_ok=True)
pdfmetrics.registerFont(TTFont('Main','C:/Windows/Fonts/arial.ttf'))
dims=json.loads((root.parent/'step/fixtures/dimensions.json').read_text())
for i,item in enumerate(dims):
    code=item['code']
    x,y,z=item['xyz_mm']
    d=' × '.join('%g'%v for v in (x,y,z))+' мм'
    if i:
        pairs=[(0,'SECTION'),(2,'HEADER'),(9,'$ACADVER'),(1,'AC1009'),(0,'ENDSEC'),(0,'SECTION'),(2,'ENTITIES')]
        for y0,h in [(0,z),(-y-120,y)]:
            points=[(0,y0),(x,y0),(x,y0+h),(0,y0+h),(0,y0)]
            for (a,b),(u,v) in zip(points,points[1:]):pairs.extend([(0,'LINE'),(8,'0'),(10,a),(20,b),(30,0),(11,u),(21,v),(31,0)])
        for py,t in [(z+52,code+'   '+d.replace(' × ',' x ').replace('мм','mm')),(33,'SIDE ENVELOPE'),(-95-y,'PLAN ENVELOPE')]:
            pairs.extend([(0,'TEXT'),(8,'0'),(10,20),(20,py),(30,0),(40,25),(1,t)])
        pairs.extend([(0,'ENDSEC'),(0,'EOF')])
        (out/(code+'.dxf')).write_bytes(''.join(f'{k}\r\n{v}\r\n' for k,v in pairs).encode('ascii'))
    for rev in ('A','B'):
        if not i: continue
        flow=int(code[-3:])+(5 if rev=='B' else 0)
        c=Canvas(str(out/f'{code}-{rev}.pdf'),pagesize=A4,invariant=1)
        c.setTitle(code+' · Контрольный паспорт '+rev)
        c.setAuthor('stBuilder')
        c.setFillColorRGB(.02,.34,.38);c.setFont('Main',12)
        c.drawString(46,780,'КОНТРОЛЬНЫЙ ПАСПОРТ                                      ВЫПУСК  '+rev+'.1')
        c.setFillColorRGB(.08,.17,.24);c.setFont('Main',25);c.drawString(46,710,'Насосный агрегат '+code)
        c.drawImage(str(root.parents[1]/'docs/chapter-4-evidence/R2'/(code+'-Three.png')),46,390,width=500,height=295,preserveAspectRatio=True)
        c.setFont('Main',13)
        for j,(a,b) in enumerate([('Габариты',d),('Подача',str(flow)+' м³/ч'),('Исходные файлы',code+'.step, '+code+'.dxf')]):
            c.drawString(46,342-j*42,a);c.drawString(242,342-j*42,b)
        c.setFont('Main',11)
        c.drawString(46,143,'Синтетический комплект для проверки передачи данных. Значения подачи')
        c.drawString(46,126,'заданы для эксперимента. Габаритный чертёж содержит контуры объёма.')
        c.drawString(46,109,'Комплект не предназначен для изготовления и подбора насоса.')
        c.showPage();c.save()
