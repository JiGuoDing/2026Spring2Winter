"""Build the financial side from the reviewed accession list and raw iXBRL, offline."""
from base import *
from lxml import etree
from decimal import Decimal,localcontext
from collections import Counter
import re
def local(e):
    return e.tag.split('}')[-1] if isinstance(e.tag,str) else ''
def value(e):
    return ' '.join(''.join(e.itertext()).split())
def numeric(e):
    fmt=e.get('format','').split(':')[-1].lower()
    if any(k.endswith('}nil') and v in ('true','1') for k,v in e.attrib.items()):return None,'nil'
    s=value(e)
    if fmt in ('zerodash','numdash','fixed-zero') and s in ('-','–','—','−'):s='0'
    elif fmt not in ('','numdotdecimal','num-dot-decimal'):return None,'unsupported_format'
    if not re.fullmatch(r'(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?',s):return None,'unsupported_value'
    if len(e):return None,'nested_markup'
    with localcontext() as ctx:
        ctx.prec=80
        n=Decimal(s.replace(',','')).scaleb(int(e.get('scale','0')))
        if e.get('sign')=='-':n=-n
        return format(n,'f'),'parsed'
def extract(path):
    tree=etree.fromstring(path.read_bytes(),etree.XMLParser(resolve_entities=False,no_network=True,recover=True,huge_tree=True))
    contexts={};units={}
    for e in tree.iter():
        kind=local(e)
        if kind=='context':
            inst=e.findtext('.//{*}instant')
            dim=any(local(z) in ('segment','scenario') for z in e.iter())
            contexts[e.get('id')]=(inst or e.findtext('.//{*}startDate'),inst or e.findtext('.//{*}endDate'),
                'instant' if inst else 'duration',dim,(e.findtext('.//{*}identifier') or '').zfill(10))
        if kind=='unit':
            units[e.get('id')]=value(e) if len(e)==1 and local(e[0])=='measure' else None
    return tree,contexts,units

def build():
    out=P/'db'/'finance.duckdb'
    if out.exists():raise FileExistsError(out)
    temp=out.with_suffix('.building')
    if temp.exists():raise FileExistsError(temp)
    c=db(temp,1,'450MB')
    docs=rows(T/'results/finance.csv')
    amendments=rows(T/'results/amendments.csv')
    c.execute("""create table filing(accession varchar primary key,cik varchar,symbol varchar,period date,received timestamp,ready timestamp,
        origin varchar,sha256 varchar,amendment_ready timestamp,source_xml blob);
        create table fact(accession varchar,ordinal integer,tag varchar,context_ref varchar,start_day date,end_day date,span varchar,
        has_dimensions boolean,unit varchar,raw_value varchar,scaled varchar,decimals varchar,status varchar);
        create table amendment(original varchar,accession varchar,accepted timestamp,ready timestamp,origin varchar);
        create table question_ref(qid varchar,accession varchar,ref_count int,matched int,answer_state varchar)""")
    for a in amendments:
        c.execute("insert into amendment values(?,?,?::timestamp,?::date+1,?)",[a['original'],a['accession'],a['accepted'],a['accepted'][:10],a['source']])
    for q in rows(T/'results/questions.csv'):
        c.execute('insert into question_ref values(?,?,?,?,?)',[q[k] for k in ('question_id','accession','references','matched','answer_status')])
    audit=[]
    for r in docs:
        acc=r['accession']
        path=A/'raw'/(acc+'.html')
        assert sha(path)==r['sha256']
        c.execute("""insert into filing select ?,?,?,?::date,?::timestamp,?::timestamp,?,?,(select min(ready) from amendment where original=?),?""",
             [acc,r['cik'],r['symbol'],r['period'],r['accepted_utc'],r['assumed_replay_utc'],r['url'],r['sha256'],acc,path.read_bytes()])
        tree,contexts,units=extract(path)
        counts=Counter()
        tmp=P/'tmp'/'facts.csv'
        with tmp.open('w',encoding='utf8',newline='') as f:
            w=csv.writer(f,lineterminator='\n')
            for pos,e in enumerate(tree.iter()):
                if local(e)!='nonFraction':continue
                ctx=e.get('contextRef')
                unit=units.get(e.get('unitRef'))
                a,b,span,dim,cik=contexts.get(ctx,(None,None,None,None,None))
                n,status=numeric(e)
                if not unit or not b or not a or cik!=r['cik']:status='unknown_context_or_unit'
                elif dim:status='dimensional'
                tag=e.get('name')
                counts[status]+=1
                w.writerow((acc,pos,tag,ctx,a,b,span,dim,unit,value(e),n,e.get('decimals'),status))
        if counts:c.execute(f"""copy fact from '{tmp.as_posix()}' (format csv, header false)""")
        audit.append(dict(accession=acc,cik=r['cik'],symbol=r['symbol'],period=r['period'],ready=r['assumed_replay_utc'],
                    total=sum(counts.values()),plain=counts['parsed'],dimensional=counts['dimensional'],
                    pending=sum(counts.values())-counts['parsed']-counts['dimensional']))
        print(now(),r['symbol'],r['period'],sum(counts.values()),flush=True)
    c.execute("""create view numeric_fact as select accession,tag,start_day,end_day,span,unit,min(scaled) amount,
         count(*) as evidence_rows from fact where status='parsed' group by all having count(distinct scaled)=1;
         checkpoint""")
    assert c.execute('select count(*) from filing').fetchone()[0]==40
    assert sum(a['total'] for a in audit)==c.execute('select count(*) from fact').fetchone()[0]
    c.close()
    temp.replace(out)
    save(R/'financial_load.csv',audit)
if __name__=='__main__':build()
