"""One-day key coverage only. A shared numeric key does not prove historical identity."""
import json,sys
from scan import RAW,HERE,records
V='pageviews-20250221-user.bz2'
E='2026-11.enwiki.2025-02.tsv.bz2'
KEYS=RAW/'enwiki-20250221-keys.bin'

def extract():
    with KEYS.with_suffix('.tmp').open('wb') as f:
        for row in records(RAW/V):
            if not row.startswith(b'en.wikipedia '):continue
            fields=row.rsplit(b' ',4)
            if len(fields)==5 and fields[1].isdigit() and int(fields[1])>0:
                f.write(fields[1]+b'\t'+fields[3]+b'\n')
    KEYS.with_suffix('.tmp').replace(KEYS)

def join(ids):
    found=set()
    rows=hits=total=lines=0
    with KEYS.open('rb') as f:
        for line in f:
            value,c=line.split()
            page=int(value)
            lines+=1
            total+=int(c)
            if page in ids:
                found.add(page)
                rows+=1
                hits+=int(c)
    s=json.loads((HERE/'evidence'/(V+'.json')).read_bytes())['counts']
    assert lines==s['en_rows']-s['unresolved_id_rows']
    assert total==s['views']-s['unresolved_id_views']
    out=dict(day='2025-02-21',revision_page_ids=len(ids),shared_ids=len(found),
             rows_with_page_id=lines,rows_linked_to_same_day_revision=rows,
             views_with_page_id=total,views_linked_to_same_day_revision=hits,
             input_views=V,input_events=E,meaning='numeric_id_intersection_only')
    (HERE/'evidence'/'key_overlap.json').write_text(json.dumps(out,indent=2)+'\n',encoding='utf8')
    print(out,flush=True)

if __name__=='__main__':
    if sys.argv[1]=='extract':
        extract()
    else:
        ids=set()
        for row in records(RAW/E):
            x=row.split(b'\t',29)
            if len(x)>=30 and x[2]==b'revision' and x[4][:10]==b'2025-02-21' and x[28].isdigit() and int(x[28])>0:
                ids.add(int(x[28]))
        join(ids)
