"""Export the whitelisted logs, the input objects, provenance and scripts. Keeps credentials out of the archive."""
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
import os,re,sys,shutil,json,hashlib
from analysis import ROOT,SIZES,compute,dump,load
from fixtures import code,row,GLB,digest
repo=ROOT.parents[1]
prev=repo/'docs/chapter-4-evidence/implementation'
here=repo/'docs/chapter-4-evidence/R11'
# Do not capture HTTP headers, personal data, service environments, env files or local configuration.
def check(b,name):
    if re.search(rb'(?i)"(jwt|login|password|eventToken|secret|token|authorization|email|privatekey|keyMaterial|phone|access_token|refresh_token)"\s*:|Bearer [a-zA-Z0-9_-]{12,}|@example\.|[C-Z]:[\\/]Users[\\/]',b):
        raise ValueError(('private data in',name))
def prepare(src,dst):
    dst.mkdir(exist_ok=True,parents=True)
    if any(dst.iterdir()):raise RuntimeError('Use a new empty work directory')
    for f in ('protocol.json','hardware.json','E2-plan.json','E2-observations.ndjson','K16.json'):
        shutil.copyfile(src/f,dst/f)
    for series in ('fixtures','pilot','E1','E2','E3','E4','E5','E6','invalid'):
        if not (src/series).is_dir():continue
        (dst/series).mkdir()
        for f in (src/series).glob('*.json'):shutil.copyfile(f,dst/series/f.name)
    live=load(dst/'E6/e6-real-step.json')
    model=src.parent/'cad/replacement/RN-0001.glb'
    if digest(model.read_bytes())!=live['replacement']['glb']:raise ValueError('CAD reference')
    shutil.copyfile(model,dst/'E6/RN-0001.glb')
    shutil.copyfile(prev/'catalog/E0.json',dst/'E0.json')
    shutil.copyfile(prev/'E6.json',dst/'E6-converter.json')
    for f in dst.rglob('*'):
        if f.is_file():
            data=f.read_bytes()
            check(data,f.name)
            if f.suffix=='.json':json.loads(data.decode('utf-8-sig'))
    here.mkdir(exist_ok=True,parents=True)
    result=compute(dst)
    dump(here/'summary.json',result)
    for f in ('K16.json','E2-plan.json','E2-observations.ndjson','hardware.json','protocol.json'):
        shutil.copyfile(dst/f,here/f)
    print('Verified input, ledgers and series',here)
def save(dst,zipname):
    manifest={}
    with ZipFile(zipname,'w',compression=ZIP_DEFLATED,compresslevel=6) as z:
        def add(rel,blob):
            if rel in manifest:
                if digest(blob)!=manifest[rel]:raise ValueError('conflicting entry '+rel)
                return
            z.writestr(rel,blob)
            manifest[rel]=digest(blob)
        for f in sorted(dst.rglob('*')):
            if f.is_file():
                b=f.read_bytes();check(b,f.name);add('raw/'+f.relative_to(dst).as_posix(),b)
        # All three nested load catalogues use a common content-addressed object pool.
        for i in range(1,1001):
            for v in 'AB':
                rec,files=row(i,v)
                for k,(name,b) in files.items():add('objects/'+rec['files'][k]['sha256']+Path(name).suffix,b)
        add('objects/'+digest(GLB)+'.glb',GLB)
        for k in ('NA-100','NA-160','NA-250'):
            ref=load(dst/'E0.json')['A1']['records'][k]
            extra=ROOT.parent/('pdm' if k=='NA-100' else 'engineering')/'fixtures'
            files={'step':ROOT.parent/'step/fixtures'/(k+'.step'),'model':ROOT.parent/'step/generated'/(k+'.glb'),
                   'image':repo/'docs/chapter-4-evidence/R2'/(k+'-Three.png'),'drawing':extra/(k+'.dxf'),'passport':extra/(k+'-B.pdf')}
            for role,file in files.items():
                b=file.read_bytes();assert digest(b)==ref['sha256'][role]
                add('reference/'+k+'/'+file.name,b)
        from fixtures import pdf
        alt=load(dst/'E6/e6-real-step.json')['replacement']
        key=code(1)
        for role,b in [('step',(ROOT.parent/'step/fixtures/NA-100.step').read_bytes()),
                       ('drawing',(ROOT.parent/'pdm/fixtures/NA-100.dxf').read_bytes().replace(b'NA-100',key.encode())),
                       ('image',(repo/'docs/chapter-4-evidence/R2/NA-100-Three.png').read_bytes()),
                       ('passport',pdf(['ENGINEERING CATALOG  /  CAD CHANGE',key+'   RELEASE B.1','Envelope: 770 x 320 x 390 mm','Flow: 105 m3/h','Head: 32 m','Power: 7.5 kW','Mass: 72 kg','Casing: cast iron']))]:
            assert digest(b)==alt['files'][role]['sha256']
            add('cad-change/'+alt['files'][role]['name'],b)
        # The GLB contains the source filename. Use the actual RN-0001 result.
        add('cad-change/'+key+'.glb',(dst/'E6/RN-0001.glb').read_bytes())
        assert manifest['cad-change/'+key+'.glb']==alt['glb']
        for f in sorted(ROOT.iterdir()):
            if f.is_file() and f.suffix in ('.py','.cjs','.ps1','.glb','.step','.html'):
                add('checks/r11/'+f.name,f.read_bytes())
        for name in ['e2.py','test_e2.py','e0.py','e6.cjs']:
            add('checks/engineering/'+name,(ROOT.parent/'engineering'/name).read_bytes())
        for name in ('config.json','package-lock.json','convert.mjs'):
            add('checks/step/'+name,(ROOT.parent/'step'/name).read_bytes())
        for f in (here/'figures').glob('*'):
            if f.suffix in ('.svg','.png'):add('figures/'+f.name,f.read_bytes())
        for f in ('summary.json','report.html'):add(f,(here/f).read_bytes())
        add('README.md',(repo/'docs/R11.md').read_bytes())
        add('SHA256SUMS.txt',''.join(f'{sha}  {name}\n' for name,sha in sorted(manifest.items())).encode())
    with ZipFile(zipname) as z:
        assert z.testzip() is None and all(digest(z.read(s))==k for s,k in manifest.items())
    print(len(manifest),'files in',zipname,zipname.stat().st_size,digest(zipname.read_bytes()))
if __name__=='__main__':
    mode,a,b=sys.argv[1:]
    if mode=='prepare':prepare(Path(a),Path(b))
    elif mode=='zip':save(Path(a),Path(b))
    else:raise SystemExit('prepare SOURCE WORK or zip WORK OUTPUT.zip')
