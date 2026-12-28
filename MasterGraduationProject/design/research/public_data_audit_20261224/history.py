from collect import *
import bz2,collections,py7zr
from py7zr.io import WriterFactory,Py7zIO
from lxml import etree
def listings():
 m={}
 for k,ext in [('events','tsv.bz2'),('text','7z')]:
  s=soup(R/(k+'.html')).find('pre')
  m[k]={a.get('href'):int(a.next_sibling.split()[-1]) for a in s.select('a[href]') if a.get('href').endswith(ext)}
 sums={l.split()[-1]:l.split()[0] for l in (R/'SHA256SUMS').read_text().splitlines()}
 assert set(m['text'])==set(sums)
 write('wm_files.csv',(dict(series=k,file=n,bytes=size,sha256=sums.get(n,'')) for k in m for n,size in sorted(m[k].items())))
 print([(k,len(v),sum(v.values())) for k,v in m.items()])
 return sums
class Reader(Py7zIO):
 def __init__(self):
  self.pos=0;self.pages=0;self.revs=0;self.matches=[];self.xml=etree.XMLPullParser(events=('end',),tag=('{*}revision','{*}page'),huge_tree=True,resolve_entities=False,no_network=True)
 def write(self,s):
  self.pos+=len(s);self.xml.feed(bytes(s))
  for _,e in self.xml.read_events():
   if e.tag.endswith('revision'):
    self.revs+=1
    rid=e.findtext('{*}id')
    if rid in wants:
     pg=e.getparent().findtext('{*}id');tm=e.findtext('{*}timestamp')
     t=e.find('{*}text');t=t if t is not None else e.find('.//{*}text')
     v=wants[rid]
     self.matches.append(dict(page=v[28],revision=rid,month=v[4][:7],page_ok=pg==v[28],time_ok=tm.replace('T',' ')[:19]==v[4][:19],body=bool(t is not None and t.text),bytes_ok=t is not None and len((t.text or '').encode())==int(v[65] or -1),sha1_equal=bool(v[67]) and e.findtext('{*}sha1')==v[67]))
   else:
    self.pages+=1
    while e.getprevious() is not None:del e.getparent()[0]
   if e.tag.endswith('revision') and rid in wants:
    self.matches[-1].update(declared=t.get('bytes','') if t is not None else '',parsed=len((t.text or '').encode()) if t is not None else -1,source=v[65],lf=t.text.count('\n') if t is not None and t.text else 0)
   e.clear()
  return len(s)
 def read(self,size=None):return b''
 def seek(self,offset,whence=0):return 0
 def flush(self):pass
 def size(self):return self.pos
class Factory(WriterFactory):
 def create(self,filename):self.f=Reader();return self.f
if __name__=='__main__':
 sums=listings()
 wants={};stats=[]
 for name in sorted(R.glob('2026-11.enwiki.2001-*.tsv.bz2')):
  rows=[x.rstrip('\n').split('\t') for x in bz2.open(name,'rt',encoding='utf8')]
  assert all(len(x)==78 for x in rows)
  rev=[v for v in rows if v[2]=='revision'];small={v[60]:v for v in rev if v[28].isdigit() and 10<=int(v[28])<=354}
  wants.update(small)
  stats.append(dict(month=name.name[15:22],events=len(rows),revisions=len(rev),distinct=len(set(v[60] for v in rev)),target=len(small)))
 print(stats,flush=True);write('events.csv',stats)
 n='enwiki-2026-12-01-p10p354.xml.7z';p=get(n,T+n)
 assert hashlib.sha256(p.read_bytes()).hexdigest()==sums[n]
 fac=Factory()
 with py7zr.SevenZipFile(p) as z:
  size=z.list()[0].uncompressed;assert len(z.list())==1 and size<=11_000_000_000
  z.extractall(factory=fac)
 t=fac.f;t.xml.close();assert size==t.pos
 print(t.pages,t.revs,t.pos,len(t.matches))
 write('body_join.csv',t.matches)
 write('body_summary.csv',[dict(pages=t.pages,revisions=t.revs,uncompressed=t.pos,eligible=len(wants),joined=len(t.matches))])

