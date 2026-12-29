"""Read the February redirect SQL table as data only. It cannot establish an opening version."""
from public_recheck30 import HOME,WORK,SQL,scope,FROZEN,raw_rows
from jan_ranges import encoded,save,read
from base import R,D,sha
from collections import Counter
import gzip,re,sys
SIGN='2070d02579c41f1851ff071ea0dda131ed66b90bc97615f31406b70078dc5eda'
PREFIX=b'INSERT INTO `redirect` VALUES '
STRING=rb"'(?:[^'\\]++|\\.)*'"
ENTRY=re.compile(rb"\((\d+),(-?\d+),("+STRING+rb"),(NULL|"+STRING+rb"),(NULL|"+STRING+rb")\)([,;])")
def parse(source,targets):
    total=0;found={};footer=None;seen=bytearray(100000000)
    for line in source:
        if line.startswith(b'-- Dump completed on '):footer=line.rstrip().decode()
        if not line.startswith(b'INSERT'):continue
        if not line.startswith(PREFIX):raise ValueError('table name')
        line=line.rstrip();i=len(PREFIX)
        while i<len(line):
            m=ENTRY.match(line,i)
            if not m:raise ValueError(('unexpected row',total,i))
            pid=int(m[1]);i=m.end()
            if not 0<pid<len(seen) or seen[pid] or (i==len(line))!=(m[6]==b';'):raise ValueError('id/terminator')
            seen[pid]=1;total+=1
            if pid in targets:
                found[pid]=dict(target_namespace=int(m[2]),quoted_target=m[3].decode('utf8'),
                    has_interwiki=m[4] not in (b"''",b"NULL"),has_fragment=m[5] not in (b"''",b"NULL"))
    if not footer or not total:raise ValueError('partial file')
    return total,found,footer
def run(write):
    assert __debug__ and sha(WORK/SQL)==SIGN==read(WORK/'source.json')['sha256']
    ids=scope()
    def load(n,path,key='details_sha256'):
        doc=read(R/(n+'.json'));return raw_rows(HOME/(path+'.jsonl.gz'),doc[key])
    known=load('opening_roles29','opening_roles29')
    extra=load('admit_open29','admit_open29_additions','addition_sha256')
    later=load('opening_late29_092','supplement29/opening_late29_092','ledger_sha256')
    comp=load('frame_proposal29_092','supplement29/frame_proposal29_092')
    prior=load('missing_directive29','missing_directive29')
    groups={r['page_id']:r['role'] for r in known}
    assert len(groups)==len(known)==1175
    for r in later:groups[r['previous']['page_id']]=r['role']
    for r in comp:groups[r['page_id']]={'redirect_version':'redirect_evidence','ordinary_version':'ordinary_evidence'}.get(r['proposal'],r['proposal'])
    for r in extra:
        assert r['page_id'] not in groups
        groups[r['page_id']]='addition'
    assert Counter(groups.values())==dict(redirect_evidence=486,ordinary_evidence=529,addition=1625,missing_body=132,body_verified_owner_disputed=28)
    assert {p for p,v in groups.items() if v=='missing_body'}=={x['page_id'] for x in ids.values()}
    with gzip.open(WORK/SQL,'rb') as f:total,found,footer=parse(f,groups)
    counts={v:Counter('listed' if p in found else 'not_listed' for p,k in groups.items() if k==v) for v in set(groups.values())}
    by_flag=Counter(('redirect' if x['same_revision_redirect'] else ('ordinary' if x['same_revision_ordinary'] else 'no_same_version'))+
                    ('/listed' if x['page_id'] in found else '/not_listed') for x in prior)
    raw=gzip.compress(b''.join(encoded(dict(page_id=p,group=g,redirect_record=found.get(p))) for p,g in sorted(groups.items())),mtime=0)
    out=R/'redirect_table30.json';path=WORK/'redirect_table30.jsonl.gz'
    if write:save(path,raw)
    assert path.read_bytes()==raw
    d=dict(script=sha(D/'redirect_table30.py'),source=SIGN,raw_source_sha1=read(WORK/'source.json')['entry']['sha1'],
        inputs={n:sha(R/(n+'.json'))for n in ['opening_roles29','opening_late29_092','admit_open29','frame_proposal29_092','missing_directive29']},
        footer=footer,rows=total,targets=len(groups),details_sha256=sha(path),counts=counts,missing_body=by_flag,
        selection=False,body_restored=False,limits='Post-cutoff, no revision in this table. Absence is not evidence of an ordinary page. Positive controls selected from already reviewed rows.')
    if write:save(out,encoded(d))
    assert out.read_bytes()==encoded(d)
    print(total,footer,counts,by_flag,sha(out))
if __name__=='__main__':run(sys.argv[1:]==['--save'])
