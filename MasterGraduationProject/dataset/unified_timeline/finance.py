"""Cross-check the frozen regulatory documents, metadata, and evidence. No SEC requests."""
import csv,json,re,sys
from datetime import datetime, timedelta
from lxml import etree
from inventory import HERE,sha

AUDIT=HERE.parents[1]/'design/research/public_data_audit_20261224'
ARCHIVE=AUDIT/'raw'
OUT=HERE/'results'
BEGIN='2025-02-01'
SPLIT='2025-03-01'
END='2025-03-08'
PRE='2024-12-01'

def read(path):
    with path.open(encoding='utf-8-sig',newline='') as stream: return list(csv.DictReader(stream))

def save(name,rows):
    OUT.mkdir(exist_ok=True)
    with (OUT/name).open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=rows[0].keys(),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)

def checked(path):
    meta=json.loads(path.with_name(path.name+'.meta').read_bytes())
    data=path.read_bytes()
    if sha(data)!=meta['sha256'] or len(data)!=meta['size']:raise ValueError(path.name)
    return data,meta

def sec_rows(cik,index):
    def load(name):
        data,meta=checked(ARCHIVE/name)
        index.append(dict(file=name,source=meta['url'],sha256=meta['sha256'],retrieved=meta['utc']))
        return json.loads(data)
    fs=load(cik+'.json')['filings']
    for rows in [fs['recent']]+[load(f['name']) for f in fs['files'] if f['filingTo']>='2023-01-01']:
        for i,acc in enumerate(rows['accessionNumber']):
            if rows['form'][i] in {'10-K','10-K/A'}:
                yield {k:rows[k][i] for k in ('accessionNumber','reportDate','form','filingDate',
                                             'acceptanceDateTime','primaryDocument')}

def normalize(txt):
    return re.sub(r'\s+','',txt.replace('\u200b','')).casefold()

def facts(data):
    root=etree.fromstring(data,etree.XMLParser(resolve_entities=False,no_network=True,recover=True,huge_tree=True))
    context={}
    values={}
    for el in root.iter():
        if el.get('name') in ('dei:EntityCentralIndexKey','dei:DocumentType','dei:DocumentPeriodEndDate'):
            values[el.get('name')]=(''.join(el.itertext()).strip(),el.get('contextRef'))
        if isinstance(el.tag,str) and el.tag.endswith('}context'):
            context[el.get('id')]=el.findtext('.//{*}endDate')
    return (values['dei:EntityCentralIndexKey'][0].zfill(10),values['dei:DocumentType'][0],
            context[values['dei:DocumentPeriodEndDate'][1]],normalize(''.join(root.itertext())))

def gate(accepted):
    """Controlled replay only. The first UTC midnight strictly after the acceptance stamp."""
    t=datetime.fromisoformat(accepted)
    if t.utcoffset()!=timedelta(0):raise ValueError(accepted)
    return (t+timedelta(days=1)).date().isoformat()+'T00:00:00Z'

def build():
    try:import duckdb
    except ModuleNotFoundError:
        sys.path.append(str(AUDIT/'.deps'))
        import duckdb
    parquet=ARCHIVE/'train-00000-of-00001.parquet'
    _,meta=checked(parquet)
    index=[dict(file=parquet.name,source=meta['url'],sha256=meta['sha256'],retrieved=meta['utc'])]
    ref=dict(duckdb.connect().execute('select _id,"references" from read_parquet(?)',[str(parquet)]).fetchall())
    assignment=read(AUDIT/'finance_evidence.csv')
    assert len(ref)==len(assignment)==5703
    pairs=read(AUDIT/'finance_pairs.csv')
    auto={r['cik']:list(sec_rows(r['cik'],index)) for r in pairs if r['role']=='source'}
    financial=[];questions=[];amend=[]
    for row in pairs:
        acc=row['accession']
        cik=row['cik']
        candidates=[v for v in auto[cik] if v['accessionNumber']==acc]
        assert len(candidates)==1
        f=candidates[0]
        assert (f['form'],f['filingDate'],f['reportDate'],f['acceptanceDateTime'])==(
            '10-K',row['filed'],row['period'],row['accepted'])
        assert row['url'].endswith('/'+acc.replace('-','')+'/'+f['primaryDocument'])
        raw,meta=checked(ARCHIVE/(acc+'.html'))
        assert meta['url']==row['url'] and len(raw)==int(row['size'])
        company,form,period,txt=facts(raw)
        ok=(company,form,period)==(cik,'10-K',row['period'])
        amendments=[v for v in auto[cik] if v['form']=='10-K/A' and v['reportDate']==row['period']]
        for a in amendments:
            amend.append(dict(cik=cik,original=acc,period=row['period'],accession=a['accessionNumber'],
                accepted=a['acceptanceDateTime'],in_replay_before_end=int(gate(a['acceptanceDateTime'])[:10]<END),
                source='https://www.sec.gov/Archives/edgar/data/'+str(int(cik))+'/'+a['accessionNumber'].replace('-','')+'/'+a['primaryDocument'],
                verification='metadata_only'))
        ids=[q['id'] for q in assignment if q['document']==row['symbol']] if row['role']=='source' else []
        for i in ids:
            refs=ref[i]
            hits=sum(normalize(x) in txt and len(normalize(x))>=24 for x in refs)
            questions.append(dict(question_id=i,accession=acc,references=len(refs),matched=hits,
                                  reference_complete=int(hits==len(refs)>0),answer_status='unverified'))
        ts=gate(row['accepted'])
        financial.append(dict(cik=cik,symbol=row['symbol'],role=row['role'],accession=acc,
            period=row['period'],filed=row['filed'],accepted_utc=row['accepted'],source_public_utc='unknown',
            assumed_replay_utc=ts,context_match=int(ok),sha256=meta['sha256'],bytes=len(raw),url=row['url'],
            retrieved=meta['utc'],amendments=len(amendments),candidate_questions=len(ids)))
    assert len(financial)==len({x['accession'] for x in financial})==40
    assert len({x['question_id'] for x in questions})==len(questions)
    save('finance.csv',financial);save('amendments.csv',amend);save('questions.csv',questions)
    save('finance_sources.csv',index)
    print('filings/context matches/questions/all refs/amendments',len(financial),sum(x['context_match'] for x in financial),
          len(questions),sum(x['reference_complete'] for x in questions),len(amend))
if __name__=='__main__':build()
