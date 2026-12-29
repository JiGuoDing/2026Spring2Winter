"""Reproject Jan page creation records. First-edit dates are for retrospective diagnosis only."""
from land import *
from importer import records
import gzip
def main():
    info=json.loads((P/'events/2025-01.json').read_bytes())
    src=source(info['input'])
    target=P/'identity/january_create.tsv.gz'
    pin=R/'january_create.json'
    if not pin.exists():
        assert sha(src)==info['sha256']
        tmp=target.with_suffix(f'.{os.getpid()}.partial')
        k=0
        with gzip.open(tmp,'xb') as f:
            for i,line in enumerate(records(src),1):
                if b'\tpage\tcreate\t' not in line[:35]:continue
                a=line.split(b'\t')
                if a[2:4]!=[b'page',b'create'] or not b'2025-01'<=a[4]<b'2025-02':continue
                assert len(a)==78 and a[0]==b'enwiki'
                f.write(b'\t'.join([str(i).encode(),a[28],a[4][:19],a[36],a[37][:19],a[38][:19]])+b'\n')
                k+=1
                if k%50000==0:print(now(),k,i,flush=True)
        assert i==info['raw_rows'] and k>0 and not target.exists()
        tmp.rename(target)
        js(pin,dict(source=info['input'],source_sha256=info['sha256'],rows=i,creates=k,
            sha256=sha(target),fields=['source_row','page_id','event','rebuilt_from_deletion','created','first_edit'],
            purpose='retrospective_only',schema='https://wikitech.wikimedia.org/wiki/Analytics/Data_Lake/Edits/MediaWiki_history_dumps'))
    assert sha(target)==json.loads(pin.read_bytes())['sha256']
    if not (P/'logs/gpu04_creationtrace.json').exists():
        send('gpu04','creationtrace',{'creationtrace/create.tsv.gz':target,'creationtrace/meta.json':pin})
if __name__=='__main__':main()
