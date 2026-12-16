"""A1 UTF-8 snapshot. No path from a ZIP is ever extracted to disk."""
import sys, csv, hashlib, json, base64, io, zipfile, re, uuid
from datetime import datetime,timezone

def require(ok,reason):
    if not ok: raise ValueError(reason)
def digest(data):
    return hashlib.sha256(data).hexdigest()
def unique(pairs):
    require(len(dict(pairs))==len(pairs),'duplicate key')
    return dict(pairs)
def encode(records,filename):
    rows=io.StringIO(newline='')
    writer=csv.writer(rows,lineterminator='\n')
    writer.writerow(['code','field','value'])
    meta=dict(schemaVersion=1,type='snapshot',packageId=str(uuid.uuid4()),createdAt=datetime.now(timezone.utc).isoformat(),products=[])
    with zipfile.ZipFile(filename,'x',zipfile.ZIP_DEFLATED) as z:
        for rec in records:
            data={k:rec[k] for k in ('space','code','title','release','iteration','status')}
            for field,val in sorted(rec['fields'].items()):writer.writerow([rec['code'],field,val])
            data['files']=[]
            for f in rec['files']:
                raw=base64.b64decode(f['data'],validate=True)
                path='files/{code}/{release}.{iteration}/'.format(**rec)+f['name']
                z.writestr(path,raw)
                data['files'].append(dict(path=path,role=f['role'],name=f['name'],origin=f['origin'],bytes=len(raw),sha256=digest(raw)))
            meta['products'].append(data)
        table=rows.getvalue().encode()
        meta['csvSha256']=digest(table)
        z.writestr('products.csv',table)
        z.writestr('manifest.json',json.dumps(meta,ensure_ascii=False,indent=2).encode())
def decode(filename):
    with zipfile.ZipFile(filename) as z:
        entries=z.infolist()
        names={x.filename for x in entries}
        require(len(entries)==len(names) and 5<=len(names)<=4002 and sum(x.file_size for x in entries)<=96*1024**2,'limits')
        for x in entries:
            require(x.file_size<=32*1024**2 and x.compress_type in (0,8) and not x.flag_bits&1,'limit')
            require(all(re.fullmatch('[a-zA-Z0-9_-][.a-zA-Z0-9_-]{0,119}',p) for p in x.filename.split('/')),'path')
        m=json.loads(z.read('manifest.json').decode(),object_pairs_hook=unique)
        require(m['schemaVersion']==1 and m['type']=='snapshot' and uuid.UUID(m['packageId']) and datetime.fromisoformat(m['createdAt']).tzinfo,'schema')
        table=z.read('products.csv')
        require(digest(table)==m['csvSha256'],'checksum')
        rows=csv.reader(io.StringIO(table.decode(),newline=''),strict=True)
        require(next(rows)==['code','field','value'],'csv')
        fields={}
        for code,key,value in rows:
            d=fields.setdefault(code,{})
            require(re.fullmatch('[a-zA-Z][a-zA-Z0-9_]{0,59}',key) and key not in d and len(value)<=150,'field')
            d[key]=value
        expected={'manifest.json','products.csv'}
        for product in m['products']:
            product['fields']=fields.pop(product['code'])
            roles=set()
            for f in product['files']:
                path='files/{code}/{release}.{iteration}/'.format(**product)+f['name']
                require(f['path']==path and path not in expected and f['role'] in ('step','drawing','passport','image') and f['role'] not in roles,'role')
                roles.add(f['role'])
                expected.add(path)
                raw=z.read(path)
                require(len(raw)==f['bytes'] and digest(raw)==f['sha256'],'checksum')
                f['data']=base64.b64encode(raw).decode()
            require({'step','drawing','passport'}<=roles,'incomplete')
        require(names==expected and not fields,'extra')
        return m['products']
if __name__=='__main__':
    try:
        if sys.argv[1]=='encode': encode(json.load(open(sys.argv[2],encoding='utf8')),sys.argv[3])
        elif sys.argv[1]=='decode': print(json.dumps(decode(sys.argv[2]),separators=(',',':')))
        else: raise ValueError('operation')
    except Exception as exc:
        sys.exit('CHECKSUM' if str(exc)=='checksum' else 'INVALID_PACKAGE')
