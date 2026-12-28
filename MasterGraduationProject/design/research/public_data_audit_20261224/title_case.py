"""A linked public topic, specific run and an independently reconstructed week."""
from crosscheck import *
from datetime import timedelta
def run():
 n="2026-11.enwiki.2017-07.tsv.bz2"
 p=get(n,H+n,500_000_000)
 assert p.stat().st_size==498422753
 q=next(x for x in read('sql_audit') if x['section']=='114')
 assert (q['query'],q['rev'],q['run'])==('20320','195294','191374')
 def fetch(suffix):
  u='run/191374/'+suffix
  return json.loads(get('q'+u.replace('/','_'),Q+u,5000000).read_bytes())
 meta=fetch('status');out=fetch('output/0/json')
 assert out['meta']==dict(run_id=191374,query_id=20320,rev_id=195294)
 assert out['headers']==['page','creation'] and meta['status']=='complete'
 high=datetime.fromtimestamp(int(meta['timestamp']),timezone.utc).replace(tzinfo=None)
 assert high==datetime.fromisoformat(q['registered'])
 hi=str(high);lo=str(high-timedelta(days=7))
 # No author data. Reconstruct title formatting from this SQL revision.
 ref=Counter(tuple(x) for x in out['rows'])
 def format_pair(title,ns,ts):
  prefix={'1':'Talk:', '14':':Category:', '15':'Category talk:', '118':'Draft:'}.get(ns,'{{ns:'+ns+'}}:')
  return '[['+prefix+title.replace('_',' ')+']]',ts
 tests={'revision_parent_zero':Counter(),'first_observed_revision':Counter(),'page_creation_time':Counter()}
 rows=0;window=0;missing=0;edges=0
 with bz2.open(p,'rb') as f:
  for line in f:
   rows+=1
   if b'presbyterian' not in line.lower():continue
   x=line.rstrip(b'\n').decode().split('\t')
   assert len(x)==78 and x[0]=='enwiki'
   ts=x[4][:19]
   if x[2]!='revision' or not lo<=ts<hi or 'presbyterian' not in x[29].casefold():continue
   window+=1
   if not x[31]:missing+=1;continue
   pair=format_pair(x[29],x[31],ts)
   if ts==lo:edges+=1
   if x[61]=='0':tests['revision_parent_zero'][pair]+=1
   if x[39]=='1':tests['first_observed_revision'][pair]+=1
   if ts==x[37][:19]:tests['page_creation_time'][pair]+=1
 results=[]
 for kind,calc in tests.items():
  results.append(dict(section=114,query=20320,revision=195294,run=191374,lo=lo,hi_exclusive=hi,events=rows,revision_title_hits=window,missing_ns=missing,lower_boundary=edges,rule=kind,reference=ref.total(),computed=calc.total(),common=(ref&calc).total(),only_output=(ref-calc).total(),only_computed=(calc-ref).total(),multiset_equal=ref==calc))
 write('title_case.csv',results)
 print(results)
if __name__=='__main__':run()
