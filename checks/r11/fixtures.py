"""Deterministic, non-production pump series. No wall-clock or operating-system metadata."""
import hashlib, json, struct, sys, zlib
from pathlib import Path
from functools import lru_cache
ROOT=Path(__file__).resolve().parent
STEP=(ROOT/'RN-0001.step').read_bytes()
GLB=(ROOT/'RN-0001.glb').read_bytes()
SEED=20261217
def digest(x):return hashlib.sha256(x).hexdigest()
def code(i):return 'RN-%04d'%i

def pdf(lines):
    ops='BT /F 15 Tf 48 775 Td 26 TL '+' '.join('('+v+') Tj T*' for v in lines)+' ET'
    parts=['<< /Type /Catalog /Pages 2 0 R >>','<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
           '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F 4 0 R >> >> /Contents 5 0 R >>',
           '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
           '<< /Length %d >>\nstream\n%s\nendstream'%(len(ops),ops)]
    pos=[];s='%PDF-1.4\n'
    for j,p in enumerate(parts,1):
        pos.append(len(s));s+=f'{j} 0 obj\n{p}\nendobj\n'
    n=len(s)
    s+='xref\n0 6\n0000000000 65535 f \n'+''.join('%010d 00000 n \n'%x for x in pos)
    return (s+'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n'%n).encode('ascii')

def draw(name):
    cells=[(0,'SECTION'),(2,'HEADER'),(9,'$ACADVER'),(1,'AC1009'),(0,'ENDSEC'),(0,'SECTION'),(2,'ENTITIES')]
    for x,y,w,h in [(0,0,770,40),(40,40,230,290),(270,143,90,84),(360,75,380,220),(0,-420,770,320)]:
        q=[(x,y),(x+w,y),(x+w,y+h),(x,y+h),(x,y)]
        for (a,b),(u,v) in zip(q,q[1:]):cells.extend([(0,'LINE'),(8,0),(10,a),(20,b),(30,0),(11,u),(21,v),(31,0)])
    cells.extend([(0,'TEXT'),(8,0),(10,0),(20,370),(30,0),(40,22),(1,name+'   770 x 320 x 330 mm'),(0,'ENDSEC'),(0,'EOF')])
    return ''.join('%s\r\n%s\r\n'%(k,v) for k,v in cells).encode('ascii')

def thumbnail():
    def chunk(tag,b):return struct.pack('>I',len(b))+tag+b+struct.pack('>I',zlib.crc32(tag+b)&0xffffffff)
    img=bytearray()
    for y in range(90):
        img.append(0)
        for x in range(180):
            c=(235,243,245)
            for left,top,w,h,col in [(13,70,154,8,(46,70,86)),(21,12,46,58,(6,117,128)),(67,33,18,17,(221,154,38)),(85,19,76,44,(70,99,115))]:
                if left<=x<left+w and top<=y<top+h:c=col
            img.extend(c)
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',180,90,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(bytes(img),9))+chunk(b'IEND',b'')
PNG=thumbnail()

def row(i,rev='A'):
    k=code(i)
    num=int(digest(f'{SEED}/{k}'.encode())[:8],16)
    flow=70+num%73+5*(ord(rev)-65)
    fields=dict(length_mm=770,width_mm=320,height_mm=330,flow_m3_h=flow,mass_g=(65+num%28)*1000,
                power_kw=[5,7.5,11][num%3],head_m=26+num%18,material='Чугун',passport_file=k+'-'+rev+'.pdf')
    lines=['ENGINEERING CATALOG   /   CONTROL SPECIMEN',k+'     RELEASE '+rev+'.1','Synthetic pump unit. For integration tests only.',
           'Flow: %s m3/h'%flow,'Head: %s m'%fields['head_m'],'Motor: %s kW'%fields['power_kw'],
           'Mass: %d kg'%(fields['mass_g']//1000),'Envelope: 770 x 320 x 330 mm','Casing: cast iron']
    blobs={'step':(k+'.step',STEP),'drawing':(k+'.dxf',draw(k)),
           'passport':(fields['passport_file'],pdf(lines)),'image':(k+'.png',PNG)}
    v={'Подача':[flow,'м³/ч'],'Длина':[770,'мм'],'Ширина':[320,'мм'],'Высота':[330,'мм'],
       'Масса':[fields['mass_g']//1000,'кг'],'Мощность':[fields['power_kw'],'кВт'],
       'Напор':[fields['head_m'],'м'],'Материал корпуса':['Чугун','']}
    item=dict(code=k,title='Агрегат '+k,version=rev+'.1',fields=fields,values=v,
              files={role:dict(name=name,sha256=digest(data),bytes=len(data)) for role,(name,data) in blobs.items()},
              glb=digest(GLB))
    return item,blobs

def generate(out):
    out.mkdir(exist_ok=True,parents=True)
    for n in [10,100,1000]:
        rows={code(i):{r:row(i,r)[0] for r in ('A','B')} for i in range(1,n+1)}
        data=json.dumps(dict(seed=SEED,size=n,records=rows),ensure_ascii=False,separators=(',',':')).encode()
        (out/f'catalog-{n}.json').write_bytes(data)
        print(n, digest(data),sum(sum(f['bytes'] for f in k['A']['files'].values()) for k in rows.values()))
if __name__=='__main__':generate(Path(sys.argv[1]))
