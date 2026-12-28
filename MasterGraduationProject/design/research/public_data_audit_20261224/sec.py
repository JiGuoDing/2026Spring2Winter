from fin import *
import os,urllib.parse
import collect
def secfile(name,url):
 assert urllib.parse.urlparse(url).hostname in ['www.sec.gov','data.sec.gov']
 if (R/name).exists():return R/name
 assert collect.UA, 'Set SEC_AUDIT_UA for uncached requests'
 time.sleep(.7)
 return get(name,url)
def submission(path):
 d=json.loads(path.read_bytes());fs=d.get('filings',{}).get('recent',d)
 return [dict(zip(fs,t)) for t in zip(*fs.values()) if t]
def run():
 collect.UA=os.environ.get('SEC_AUDIT_UA')
 secfile('edgar2024.html','https://www.sec.gov/files/edgar2024.html')
 root='https://www.sec.gov'
 index=secfile('log.html',root+'/data-research/sec-markets-data/edgar-log-file-data-sets')
 if index:print([x['href'] for x in soup(index).select('a[href]') if x.text.strip()=='2024'])
 out=[]
 for c in selected():
  prefix='https://data.sec.gov/submissions/'
  p=secfile(c+'.json',prefix+'CIK'+c+'.json')
  if not p:continue
  data=submission(p)
  for f in json.loads(p.read_bytes())['filings']['files']:
   if f['filingTo']>='2023-01-01' and f['filingFrom']<='2025-12-31':
    f2=secfile(f['name'],prefix+f['name'])
    if f2:data+=submission(f2)
  docs=sorted([r for r in data if r['form']=='10-K' and '2022-01-01'<=r['reportDate']<='2025-12-31'],key=lambda r:r['filingDate'])
  if not docs:continue
  # Match the packaged 10-K by actual period from inline XBRL.
  matches=[]
  for tick,ci,t in files[c]:
   periods=re.findall(rb'<(?:\w+:)?endDate>(\d{4}-\d\d-\d\d)<',t)
   modes=collections.Counter(v.decode() for v in periods)
   for m in re.finditer(rb'<(?:\w+:)?nonNumeric[^>]+name="dei:DocumentPeriodEndDate"[^>]*>',t,re.I):
    cr=re.search(rb'contextRef="([^"]+)"',m[0],re.I)
    if cr:
     hit=re.search(rb'<(?:\w+:)?context\b[^>]*id="'+re.escape(cr[1])+rb'"[^>]*>(.*?)</(?:\w+:)?context>',t,re.S)
     if hit:
      e=re.search(rb'<(?:\w+:)?endDate>([\d-]+)<',hit[1])
      if e:matches.append((tick,e[1].decode()))
    break
  print(c,matches,flush=True)
  for tick,period in matches:
   pair=[j for j,r in enumerate(docs) if r['reportDate']==period]
   if len(pair)!=1:continue
   for k,row in enumerate(docs[pair[0]:pair[0]+2]):
    acc=row['accessionNumber'];url=root+'/Archives/edgar/data/'+str(int(c))+'/'+acc.replace('-','')+'/'+row['primaryDocument']
    f=secfile(acc+'.html',url)
    txt=f.read_bytes() if f else b''
    out.append(dict(cik=c,symbol=tick,role=['source','next'][k],period=row['reportDate'],filed=row['filingDate'],accepted=row['acceptanceDateTime'],accession=acc,url=url,size=len(txt),cik_match=cik(txt)==c,period_in_body=row['reportDate'].encode() in txt))
  if out:write('finance_pairs.csv',out)
if __name__=='__main__':
 files=collections.defaultdict(list)
 for item in corpus():files[item[1]].append(item)
 run()
