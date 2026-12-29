"""Trace the single missing range through an earlier public dump. Keep evidence separate from full histories."""
from base import *
import bz2,requests,re,xml.etree.ElementTree as ET
from land import send
def run():
    pid=31067464
    assert json.loads((R/'opening_archive_coverage.json').read_bytes())['missing_examples']==[pid]
    idx='enwiki-20250123-pages-articles-multistream-index19.txt-p30121851p31308442.bz2'
    xml=idx.replace('-index19.txt','19.xml')
    root='https://wikimedia.bytemark.co.uk/wikimedia.org/dumps/enwiki/20250123/'
    hashes={l.split()[1]:l.split()[0] for l in (P/'roster_jan23/sha1sums.txt').read_text().splitlines() if len(l.split())==2}
    headers={'User-Agent':'PublicDataThesisAudit/1.0 (academic historical data inventory)','Accept-Encoding':'identity'}
    base=P/'historical_exception';base.mkdir(exist_ok=True)
    ip=base/idx
    if not ip.exists():
        resp=requests.get(root+idx,headers=headers,timeout=(15,120))
        resp.raise_for_status()
        assert hashlib.sha1(resp.content).hexdigest()==hashes[idx]
        with ip.open('xb') as f:f.write(resp.content)
    assert hashlib.sha1(ip.read_bytes()).hexdigest()==hashes[idx]
    pos=end=None
    for line in bz2.decompress(ip.read_bytes()).splitlines():
        addr,k,title=line.split(b':',2)
        if int(k)==pid:
            pos=int(addr)
            header=title.decode().replace(' ','_')
        if pos is not None and int(addr)>pos:
            end=int(addr)-1;break
    assert pos and end and end-pos<10000000
    print(now(),pos,end,flush=True)
    with requests.get(root+xml,headers=dict(headers,Range=f'bytes={pos}-{end}'),stream=True,timeout=(15,80)) as resp:
        assert resp.status_code==206 and resp.headers.get('Content-Range','').startswith(f'bytes {pos}-{end}/')
        chunk=resp.content
    assert len(chunk)==end-pos+1
    raw=bz2.decompress(chunk)
    match,=[x for x in ET.fromstring(b'<root>'+raw+b'</root>') if x.findtext('id')==str(pid)]
    rev=match.find('revision')
    body=rev.find('text').text.encode()
    sha1=int.from_bytes(hashlib.sha1(body).digest(),'big')
    assert sha1==int(rev.findtext('sha1'),36)
    assert int(rev.findtext('id'))==1256595841 and rev.findtext('timestamp')=='2024-11-10T18:23:57Z'
    assert match.findtext('title').replace(' ','_')==header=='Hiroki_Iizuka_(footballer)'
    assert len(body)==2421 and match.findtext('ns')=='0'
    report=dict(page_id=pid,rev=int(rev.findtext('id')),parent=rev.findtext('parentid'),ts=rev.findtext('timestamp'),
        xml_url=root+xml,index_url=root+idx,index_sha1=hashes[idx],byte_range=[pos,end],
        verified_index=True,entire_xml_digest_verified=False,revision_sha1=rev.findtext('sha1'),model=rev.findtext('model'),
        body_bytes=len(body),body_sha256=hashlib.sha256(body).hexdigest(),redirect=match.find('redirect') is not None,
        full_history=False,sample_drawn=False)
    dest=base/'opening.wiki'
    if not dest.exists():
        with dest.open('xb') as w:w.write(body)
    assert sha(dest)==report['body_sha256']
    js(R/'historical_exception.json',report)
    print(report,flush=True)
    if not (P/'logs/gpu04_opening_exception.json').exists():
        send('gpu04','opening_exception',{'exceptions/31067464/1256595841.wiki':dest,
            'exceptions/31067464/evidence.json':R/'historical_exception.json','exceptions/31067464/'+idx:ip})
if __name__=='__main__':run()
