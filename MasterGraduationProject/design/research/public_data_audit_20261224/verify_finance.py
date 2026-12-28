from fin import *
from lxml import html as lh
from decimal import Decimal
def financial():
 pairs=list(csv.DictReader(open('finance_pairs.csv',encoding='utf-8-sig')))
 q=list(csv.DictReader(open('finance_evidence.csv',encoding='utf-8-sig')))
 items={i:[norm(s) for s in refs] for i,refs in duckdb.sql("""select _id,"references" from 'raw/*.parquet'""").fetchall()}
 results=[]
 for row in pairs:
  if row['role']!='source':continue
  doc=row['symbol'];p=R/(row['accession']+'.html')
  if not p.exists():continue
  txt=texts(p.read_bytes())
  keys=[x['id'] for x in q if x['document']==doc]
  matched=[i for i in keys if all(s in txt for s in items[i])]
  results.append(dict(cik=row['cik'],symbol=doc,accession=row['accession'],unique_in_zip=len(keys),all_refs_in_sec=len(matched),unresolved='|'.join(sorted(set(keys)-set(matched)))))
 print('matched',len(results),sum(r['unique_in_zip'] for r in results),sum(r['all_refs_in_sec'] for r in results))
 write('finance_originals.csv',results)
 vals=[]
 for r in pairs:
  if r['symbol']!='CBOE':continue
  tr=lh.parse(str(R/(r['accession']+'.html'))).xpath('//tr')
  label='data and access solutions' if r['role']=='source' else 'data vantage'
  rows=[]
  for rr in tr:
   tds=[''.join(c.itertext()).replace('\u200b','').strip() for c in rr.xpath('./td')]
   nums=[v for v in tds if re.fullmatch(r'\d+\.\d',v)]
   if tds and label==tds[0].lower() and len(nums)==3:
    table=' '.join(rr.xpath('ancestor::table[1]')[0].itertext()).replace('\u200b','').split()
    if table[:3]==[str(int(r['period'][:4])-x) for x in range(3)]:rows.append(nums)
  assert len(rows)==1,rows
  curr,prev,old=map(Decimal,rows[0])
  vals.append(dict(accession=r['accession'],through=r['period'],metric=label,latest=curr,prior=prev,base=old,increase_million=curr-old))
 print(vals)
 write('financial_example.csv',vals)
if __name__=='__main__':financial()
