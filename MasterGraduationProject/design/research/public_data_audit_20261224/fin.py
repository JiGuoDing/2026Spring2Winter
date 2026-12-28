"""Check complete FinDER evidence via contiguous whitespace-normalized matches."""
from collect import *
import duckdb,ahocorasick,zipfile,html,collections
from lxml import etree
def norm(s):return re.sub(r'\s+','',s.replace('\u200b','')).casefold()
def cik(t):
 m=re.search(rb'<(?:\w+:)?identifier(?: [^>]*)?>(\d+)<',t,re.I)
 return m[1].decode().zfill(10) if m else ''
def key(s):return hashlib.sha256(('research-20261224:'+s).encode()).hexdigest()
def corpus():
 with zipfile.ZipFile(R/'10-k.zip') as z:
  for name in sorted(set(z.namelist())):
   if re.fullmatch(r'10k/[^/]+\.html',name):
    t=z.read(name); yield name[4:-5],cik(t),t
def selected():
 ids=sorted(set(c for _,c,_ in corpus() if c),key=key)
 return ['0001374310']+[x for x in ids if x!='0001374310'][:19]
def texts(t):
 tree=etree.fromstring(t,etree.XMLParser(resolve_entities=False,no_network=True,recover=True,huge_tree=True))
 return norm(''.join(tree.itertext()))
def run():
 assert hashlib.sha256((R/'10-k.zip').read_bytes()).hexdigest()=='4e1bff2b5e37ba3429d3ddb8a15d447c7903d4fafd59a4efdbefba08a2036aa0'
 rows=duckdb.sql("""select _id, "references", reasoning, "type",category from 'raw/*.parquet' order by _id""").fetchall()
 a=ahocorasick.Automaton();hits={}
 for i,refs,*_ in rows:
  for ref in refs:
   s=norm(ref)
   if len(s)>=24 and s not in hits:a.add_word(s,s);hits[s]=set()
 a.make_automaton()
 docs=[]
 for tick,c,t in corpus():
  txt=texts(t)
  for _,s in a.iter(txt):hits[s].add(tick)
  docs.append(dict(file=tick,cik=c,length=len(txt)))
  if len(docs)%100==0:print('docs',len(docs),flush=True)
 write('finance_inventory.csv',docs)
 out=[]
 for i,refs,reason,kind,cat in rows:
  v=[hits.get(norm(s),set()) for s in refs]; common=set.intersection(*v) if v else set()
  out.append(dict(id=i,refs=len(v),matched=sum(bool(s) for s in v),common=len(common),document='|'.join(sorted(common)) if len(common)==1 else '',reasoning=reason,category=cat,kind=kind))
 write('finance_evidence.csv',out)
 print(len(out),sum(x['common']==1 for x in out),sum(x['refs'] for x in out),sum(x['matched'] for x in out))
if __name__=='__main__':run()
