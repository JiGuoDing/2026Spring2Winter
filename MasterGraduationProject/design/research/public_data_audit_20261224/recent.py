import history as h
from collect import *
import py7zr,bz2
sums=h.listings()
summary=[];out=[]
for month,lo,hi in [('2024-02',75901582,75994485),('2026-11',84529819,84900564)]:
 n='2026-11.enwiki.'+month+'.tsv.bz2';fp=R/(n+'.part')
 if not fp.exists():
  a=requests.get(H+n,headers={'User-Agent':UA,'Range':'bytes=0-4194303'},timeout=60)
  assert a.status_code==206 and len(a.content)==4194304;fp.write_bytes(a.content)
 ls=bz2.BZ2Decompressor().decompress(fp.read_bytes()).decode('utf8',errors='replace').split('\n')[:-1]
 rows=[l.split('\t') for l in ls];assert all(len(l)==78 for l in rows)
 v=[l for l in rows if l[2]=='revision']
 h.wants={l[60]:l for l in v if l[28].isdigit() and lo<=int(l[28])<=hi}
 n=f'enwiki-2026-12-01-p{lo}p{hi}.xml.7z'
 p=get(n,T+n,260_000_000);assert hashlib.sha256(p.read_bytes()).hexdigest()==sums[n]
 fac=h.Factory()
 with py7zr.SevenZipFile(p) as z:
  size=z.list()[0].uncompressed;print('size',size,flush=True)
  assert len(z.list())==1 and size<20_000_000_000
  z.extractall(factory=fac)
 t=fac.f;t.xml.close();assert t.pos==size
 out.extend(t.matches)
 summary.append(dict(month=month,part_sha256=hashlib.sha256(fp.read_bytes()).hexdigest(),rows=len(rows),first=rows[0][4],last=rows[-1][4],rev=len(v),shard=n,uncompressed=size,pages=t.pages,revs=t.revs,eligible=len(h.wants),joined=len(t.matches)))
 print(summary[-1],flush=True)
 write('recent_summary.csv',summary)
 write('recent_join.csv',out)

