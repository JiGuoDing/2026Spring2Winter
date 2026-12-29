"""Read the audit release, checking exact byte ranges, bzip2 CRC and chronology."""
import bz2,requests,hashlib,time,sys,csv,json,sqlite3
from extract import P,AUDIT,fresh,sha
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
def load(m):
    fn=f'2026-11.enwiki.2024-{m}.tsv.bz2'
    size=next(int(x['bytes']) for x in csv.DictReader((AUDIT/'wm_files.csv').open(encoding='utf-8-sig')) if x['file']==fn)
    url='https://dumps.wikimedia.org/other/mediawiki_history/2026-11/enwiki/'+fn
    step=16777216
    def fetch(i):
        dst=P/f'{m}.{i:04}'
        start=step*i;end=min(start+step,size)-1
        if dst.exists():
            assert dst.stat().st_size==end-start+1
            return dst
        for trial in range(5):
            try:
                r=requests.get(url,headers={'Range':f'bytes={start}-{end}','User-Agent':'PublicDataThesisAudit/1.0 (academic source feasibility check; interactive research via OpenAI Codex)'},timeout=(12,65))
                r.raise_for_status()
                if r.headers.get('Content-Range')!=f'bytes {start}-{end}/{size}' or len(r.content)!=end-start+1:raise ValueError('incorrect range')
                with dst.open('xb') as f:f.write(r.content)
                print('downloaded',m,i,flush=True);return dst
            except (requests.RequestException,ValueError) as e:
                print(i,type(e).__name__,flush=True)
                if trial==4:raise
                time.sleep(3*2**trial)
    full=P/('feb.tsv.bz2' if m=='02' else 'jan.tsv.bz2')
    if full.exists() and full.stat().st_size==size:
        parts=[full]
    else:
        parts=list(map(fetch,range((size+step-1)//step)))
    dg=hashlib.sha256();dec=bz2.BZ2Decompressor();buf=b'';n=0;last=b'';counts=Counter();undated=0
    db=fresh(P/f'events{m}.db')
    db.execute('create table events(seq integer primary key,ts text,kind text,page int,title text,ns int,rev int,parent int,bytes int,digest text,created text)')
    for p in parts:
        with p.open('rb') as f:
            while chunk:=f.read(524288):
                dg.update(chunk);data=dec.decompress(chunk)
                while dec.eof and dec.unused_data:
                    rest=dec.unused_data;dec=bz2.BZ2Decompressor();data+=dec.decompress(rest)
                rows=(buf+data).split(b'\n');buf=rows.pop()
                for line in rows:
                    n+=1;v=line.split(b'\t',29)
                    if len(v)<30:raise ValueError(n)
                    if not v[4]:undated+=1;continue
                    if v[4]<last:counts['out_of_order']+=1
                    last=v[4]
                    if m=='02' and last>=b'2024-02-01 06:00:00':continue
                    if v[2] not in (b'revision',b'page') or not v[28].isdigit():continue
                    page=int(v[28])
                    if not (10<=page<=354 or 75901582<=page<=75994485):continue
                    x=line.decode('utf8').split('\t')
                    assert len(x)==78 and x[0]=='enwiki'
                    kind='rev' if x[2]=='revision' else x[3]
                    counts[kind]+=1
                    db.execute('insert into events values(?,?,?,?,?,?,?,?,?,?,?)',(n,x[4][:19],kind,page,x[29],int(x[31]) if x[31] else None,int(x[60] or 0),int(x[61] or 0),int(x[65] or -1),x[67],x[37][:19]))
    assert dec.eof and not buf
    db.execute('create index page_time on events(page,ts)');db.commit()
    summary=dict(file=fn,url=url,bytes=size,sha256=dg.hexdigest(),rows=n,last=last.decode(),undated=undated,selected=counts)
    (P/f'events{m}.json').write_text(json.dumps(summary,indent=2));print(summary)
if __name__=='__main__':load(sys.argv[1])
