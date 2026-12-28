from sec import *
from collections import Counter
def logs():
 collect.UA=os.environ.get('SEC_AUDIT_UA')
 for d in ('20240216','20240217'):
  n='log'+d+'.zip'
  if not (R/n).exists():
   assert collect.UA
   u=next(a['href'] for a in soup(R/'edgar2024.html').select('a[href]') if a.text.strip()==n)
   assert urllib.parse.urlparse(u).hostname=='www.sec.gov'
   get(n,u,850_000_000)
def check():
 files=list(csv.DictReader(open('finance_pairs.csv',encoding='utf-8-sig')))
 summary=[];hour=[]
 for f in sorted(R.glob('log*.zip')):
  keys={urllib.parse.urlparse(x['url']).path.encode():x['accession'] for x in files}
  acc={x['accession'].replace('-','').encode():x['accession'] for x in files}
  prefixes=tuple(set(k.rsplit(b'/',2)[0]+b'/' for k in keys))
  tot=invalid=blank=outside=normalised=0;counts=Counter();start=b'';end=b''
  day=(f.stem[3:7]+'-'+f.stem[7:9]+'-'+f.stem[9:11]).encode()
  valid=re.compile(rb'^"\d{4}-\d\d-\d\dT(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d\.\d{3}-0500","')
  with zipfile.ZipFile(f) as z:
   with z.open(f.stem+'.csv') as stream:
    assert next(stream).strip()==b'time,"uri_path"'
    for l in stream:
     tot+=1
     if not valid.match(l):
      fields=l.split(b',',1)
      candidate=b'","'.join(i.strip().strip(b'"').strip() for i in fields)
      l=b'"'+candidate+b'"'
      if not valid.match(l):
       invalid+=1;blank+=int(not fields[0].strip().strip(b'"').strip());continue
      normalised+=1
     if l[1:11]!=day:outside+=1;continue
     t=l[1:29]
     if not start or t<start:start=t
     if t>end:end=t
     if b'/Archives/edgar/data/' not in l:continue
     t,_,path=l.rstrip().strip(b'"').partition(b'","')
     if not path.startswith(prefixes):continue
     if path in keys:counts[t[:13],keys[path],'primary']+=1
     else:
      a=path.split(b'/')
      if len(a)>=6:
       code=a[5].split(b'.')[0].replace(b'-',b'')
       if code in acc:counts[t[:13],acc[code],'other']+=1
  summary.append(dict(archive=f.name,rows=tot,blank=blank,invalid_incl_blank=invalid,other_day=outside,valid=tot-invalid-outside,earliest=start.decode(),latest=end.decode(),main=sum(v for k,v in counts.items() if k[-1]=='primary'),other=sum(v for k,v in counts.items() if k[-1]=='other')))
  summary[-1]['normalised']=normalised
  hour.extend(dict(hour=h.decode(),accession=a,kind=k,visits=v) for (h,a,k),v in sorted(counts.items()))
  print(summary[-1],flush=True)
 if summary:write('log_summary.csv',summary)
 if hour:write('log_match.csv',hour)
if __name__=='__main__':
 if 'download' in sys.argv:logs()
 else:check()
