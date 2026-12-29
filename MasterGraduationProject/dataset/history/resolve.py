"""Offline checks for the opening sample. Do not expose the change-selected cohort to a policy."""
from identity_input import *
from service import Store,START,NotAvailable
from redirect_source import classify
import payload
class Opening:
    """Only handles the pinned initial instant. No title fallback or automatic second hop."""
    def __init__(self,store):
        self.store=store
        self.c=store.c
        self.c.execute(f"""create temp view historical_states as select * from read_parquet('{(H/'states.parquet').as_posix()}');
            create temp table direct_edges as select * from read_parquet('{(H/'opening_links.parquet').as_posix()}');
            create temp table reviewed as select * from read_parquet('{(H/'opening.parquet').as_posix()}')
              where screen in ('direct','text_candidate','qualified','body_review','lineage_review')""")
    def identity(self,s,pid):
        self.store.authorize(s,'wiki')
        if s.at!=START:raise NotAvailable('opening snapshot only')
        data=self.c.execute("""select page_id,generation,rev,title,screen,fragment,target from reviewed
                     where page_id=?""",[pid]).fetchall()
        if len(data)!=1:raise NotAvailable('missing or unresolved identity')
        return data[0]
    def trace(self,s,pid):
        a=self.identity(s,pid)
        if a[4]=='text_candidate':return (a,)
        if a[4]!='direct':raise NotAvailable('unsupported directive or uncertainty')
        row=self.c.execute("""select dest from direct_edges where page_id=? and rev=? and
                      decision='one_step_candidate' and target=?""",[pid,a[2],a[6]]).fetchone()
        if row is None:raise NotAvailable('unknown or ambiguous target')
        b=self.identity(s,row[0])
        if b[4]!='text_candidate' or a[6]!=b[3] or a[0]==b[0]:raise NotAvailable('cannot follow')
        return a,b
def run():
    from verify import blocked
    s=Store('week')
    try:
        opening=Opening(s)
        snap=s.snapshot('alpha',START)
        c=s.c
        candidate=c.execute("select page_id,decision from direct_edges order by page_id").fetchall()
        cases=[];invalid=0
        for pid,expected in candidate:
            if expected!='one_step_candidate':
                blocked(NotAvailable,opening.trace,snap,pid)
                invalid+=1
                continue
            a,b=opening.trace(snap,pid)
            cases.append((pid,a[2],b[0],b[2]))
        assert cases and len(candidate)==596 and invalid==547 and len(cases)==49
        blocked(PermissionError,opening.trace,s.snapshot('gamma',START),cases[0][0])
        blocked(NotAvailable,opening.trace,s.snapshot('alpha',START+timedelta(seconds=1)),cases[0][0])
        # Regenerate the latest source/destination states independently from the timeline.
        matched=c.execute("""with ids as (select page_id from direct_edges where decision='one_step_candidate'
                     union select dest from direct_edges where decision='one_step_candidate'),
            last_seen as (select * from historical_states where ts<'2025-02-01' and page_id in (select * from ids)
                     qualify row_number() over(partition by page_id order by ts desc)=1)
            select count(*) from direct_edges d join last_seen a on d.page_id=a.page_id and d.rev=a.rev
              join last_seen b on d.dest=b.page_id and a.target=b.title and a.ns=0 and b.ns=0
              join reviewed z on b.rev=z.rev and b.page_id=z.page_id
              where a.status='live' and b.status='live' and a.kind='direct' and b.kind='no_directive'
              and d.decision='one_step_candidate'""").fetchone()[0]
        assert matched==len(cases)
        # Check visible directive changes against the separately built document pack.
        switches=[]
        for example in json.loads((R/'identity_checks.json').read_bytes())['examples']:
            if example['type'] not in ('redirect_on','redirect_off'):continue
            pid=example['page_id'];t=datetime.fromisoformat(example['event_utc'])
            for cut in (t,t+timedelta(seconds=1)):
                row=c.execute("""select rev,kind,target,fragment from historical_states
                  where page_id=? and ts<? order by ts desc limit 1""",[pid,cut]).fetchone()
                if row[1]=='direct' and cut==t and example['prior'][0]<'2024-12-01':continue
                digest=c.execute("select content_hash from verified_document where rev=? and page_id=?",[row[0],pid]).fetchone()
                assert digest
                raw=payload.get(digest[0])
                assert classify(raw)==tuple(x or '' for x in row[1:])
                switches.append(row[0])
        result=dict(at=START,checked_direct=len(candidate),one_step_verified=matched,denied=invalid,
                    independent_pack_versions=switches,one_step_example=cases[0],wrong_scope_and_time_denied=True)
        js(R/'opening_checks.json',result)
        print('PASS',result)
    finally:s.close()
if __name__=='__main__':run()
