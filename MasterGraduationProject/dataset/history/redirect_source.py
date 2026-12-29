"""Classify historical source text, read-only. Stream TSV via stdout. Python 3.8+."""
import re,sys,hashlib,gzip,zlib,sqlite3,json
from pathlib import Path
PIN={'enwiki-2026-12-01-p10p354.xml.7z':'30a5776b8d90cbc444ce7d3ed6ba085633c6bed40b31fa6e875bd4fa59149379',
     'enwiki-2026-12-01-p75901582p75994485.xml.7z':'5e0ba87cac63a78b0b564db74806ed0d52d6d338f6f3ce63faf159cc0c50a1f8'}
def classify(text):
    text=text.lstrip('\ufeff \t\r\n')
    if not text:return 'empty','',''
    if text.startswith('<!--'):
        trimmed=re.sub(r'\A(?:<!--.*?-->\s*)+','',text,flags=re.S)
        if re.match(r'#\s*redirect',trimmed,re.I):return 'uncertain','',''
    if not re.match(r'#\s*redirect',text,re.I):return 'no_directive','',''
    m=re.match(r'#redirect\s*:?\s*\[\[([^\[\]{}\r\n\t|<>]+)\]\]',text,re.I)
    if not m:return 'uncertain','',''
    name,_,fragment=m[1].partition('#')
    name=re.sub(r'[ _]+','_',name.strip(' _'))
    if not name or any(x in name for x in ('%','&','\x00')):return 'uncertain','',''
    if ':' in name:return 'qualified',name,fragment
    return 'direct',name,fragment
def scan(root):
    with gzip.GzipFile(fileobj=sys.stdout.buffer,mode='wb',mtime=0,compresslevel=2) as dest:
        for number,(name,pin) in enumerate(sorted(PIN.items())):
            meta=json.loads((root/(name+'.json')).read_bytes())
            assert meta['sha256']==pin
            path=root/(name+'.sqlite')
            c=sqlite3.connect(path.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
            c.execute('pragma query_only=on')
            c.execute('pragma cache_size=-200000')
            counts=0
            for rev,page,ts,parent,size,status,digest,body in c.execute("""
              select r.rev,r.page,r.ts,r.parent,r.bytes,r.status,r.digest,b.body
              from revision r left join content b on b.digest=r.digest order by r.rev"""):
                kind,target,fragment='missing','',''
                if status in ('ok','empty'):
                    raw=zlib.decompress(body)
                    assert len(raw)==size and int(hashlib.sha1(raw).hexdigest(),16)==int(digest,36)
                    kind,target,fragment=classify(raw.decode())
                assert ts<'2025-03-08'
                row=[number,rev,page,ts,parent,size,status,digest,kind,target,fragment]
                dest.write(('\t'.join('' if t is None else str(t) for t in row)+'\n').encode())
                counts+=1
            assert counts==meta['counts']['total']-meta['counts']['future']
            c.close()
            print(name,counts,file=sys.stderr,flush=True)
if __name__=='__main__':scan(Path('.'))
