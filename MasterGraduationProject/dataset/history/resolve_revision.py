"""Retain a revision-level mapping dispute. Do not reinterpret it as a permanent page alias."""
from base import *
def run():
    case=json.loads((R/'december_exception.json').read_bytes())
    observed=int(case['raw'][0]['page']);pid=case['expected_page'];rev=case['expected_rev']
    ids=[pid,observed];result={}
    c=db(threads=1,limit='130MB')
    for key,p,r in [('earlier',P/'roster_jan23',R/'jan23'),('later',P/'roster',R)]:
        meta=json.loads((p/'progress.json').read_bytes())
        assert (r/'roster_source.json').exists() and meta['files']==68
        f=(p/meta['directory']).as_posix()
        data=c.execute(f"""select page_id,ns,title,rev,nbytes,is_redirect from read_parquet('{f}/pages_*.parquet')
                    where page_id in ({pid},{observed}) order by page_id""").fetchall()
        result[key]=[dict(page_id=i,ns=ns,rev=v,nbytes=n,redirect=red,title_hash=hashlib.sha256((title or '').encode()).hexdigest(),
             matches_xml_revision=v==rev and n==case['xml'][1]) for i,ns,title,v,n,red in data]
    result.update(event_page=observed,xml_page=pid,revision=rev,permanent_alias=False,admitted=False)
    js(R/'page_dispute.json',result);print(result)
if __name__=='__main__':run()
