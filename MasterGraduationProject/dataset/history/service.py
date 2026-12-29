"""Historical read facade, no SQL accepted from callers. All instants UTC."""
from base import *
from dataclasses import dataclass
from queue import Queue
from threading import Thread
from time import perf_counter_ns
import socket,sqlite3,re,uuid

START=datetime(2025,2,1)
STOP=datetime(2025,3,8)

class NotAvailable(Exception):pass

def instant(value):
    t=datetime.fromisoformat(value) if isinstance(value,str) else value
    if t.tzinfo is not None:t=t.astimezone(timezone.utc).replace(tzinfo=None)
    if not START<=t<STOP:raise ValueError('outside approved window')
    return t

@dataclass(frozen=True)
class Snapshot:
    release:str
    tenant:str
    at:datetime

class Store:
    def __init__(self,release):
        if not re.fullmatch('[a-z0-9_]+',release):raise ValueError('invalid release')
        self.c=db(P/'db'/(release+'.duckdb'),threads=2,limit='650MB',ro=True)
        self.release=self.c.execute('select id from release_info').fetchone()[0]
        assert release==self.release
    def snapshot(self,tenant,at):
        return Snapshot(self.release,tenant,instant(at))
    def authorize(self,s,scope):
        if s.release!=self.release or not self.c.execute("""
          select 1 from policy where tenant=? and scope=? and valid_from<=? and valid_until>?
          """,[s.tenant,scope,instant(s.at),s.at]).fetchone():raise PermissionError('not authorized')
    def filing(self,s,symbol):
        self.authorize(s,'filings')
        row=self.c.execute("""select accession,period,ready from filing
          where symbol=? and ready<=? order by period desc,ready desc limit 1""",[symbol,s.at]).fetchone()
        if not row:raise NotAvailable('no visible report')
        if self.c.execute('select 1 from amendment where original=? and ready<=?',[row[0],s.at]).fetchone():
            raise NotAvailable('amended report needs field review')
        return row
    def fact(self,s,symbol,tag,unit):
        acc,period,ready=self.filing(s,symbol)
        facts=self.c.execute("""select amount from numeric_fact where accession=? and tag=? and unit=?
              and end_day=? and span='instant'""",[acc,tag,unit,period]).fetchall()
        if len(facts)!=1:raise NotAvailable('no unique simple instant fact')
        return acc,period,tag,unit,facts[0][0]
    def traffic_date(self,s,day):
        self.authorize(s,'wiki')
        if not re.fullmatch(r'\d{4}-\d\d-\d\d',day):raise ValueError(day)
        row=self.c.execute("select part,input_sha256 from part where kind='pageview' and part=? and ready<=?",
            [day.replace('-',''),s.at]).fetchone()
        if not row:raise NotAvailable('not published or not ingested')
        return row
    def traffic(self,s,day):
        self.traffic_date(s,day)
        return self.c.execute("""select sum(visits),sum(visits) filter(page_id is null),count(*)
          from pageview where day_utc=?::date and ready<=?""",[day,s.at]).fetchone()
    def edit_window(self,s,days,ending=None):
        """UTC calendar days, anchored on an explicit date or the latest scheduled readable day."""
        self.authorize(s,'wiki')
        if type(days)!=int or not 1<=days<=97:raise ValueError('days')
        if ending is None:
            ending=self.c.execute('select max(day_utc) from daily where view_ready<=?',[s.at]).fetchone()[0]
        if type(ending)!=date:raise ValueError('ending')
        first=ending-timedelta(days=days-1)
        rows=self.c.execute("""select d.day_utc,p.input_sha256
          from daily d join part p on p.part=strftime(d.day_utc,'%Y%m%d')
          where p.kind='edited_day' and p.ready=d.view_ready and p.ready<=?
          and d.day_utc between ? and ? order by 1""",[s.at,first,ending]).fetchall()
        if len(rows)!=days or any(t!=first+timedelta(days=i) for i,(t,_) in enumerate(rows)):
            raise NotAvailable('incomplete or unpublished joint interval')
        return tuple(rows)
    def edited_activity(self,s,days,ending=None):
        versions=self.edit_window(s,days,ending)
        return self.c.execute("""select day_utc,count(*) as edited_ids,count(visits) as same_id,
                 count(*) filter(status='main') as candidates,count(matched_main_visits) as same_title,
                 sum(matched_main_visits) as visits_matched
            from edited_day where day_utc between ? and ? and ready<=?
            group by day_utc order by day_utc""",[versions[0][0],versions[-1][0],s.at]).fetchall()
    def window(self,s,lo,hi):
        self.authorize(s,'wiki')
        if lo<datetime(2024,12,1) or hi>s.at or lo>=hi:raise NotAvailable('window')
    def revisions(self,s,lo,hi):
        self.window(s,lo,hi)
        return self.c.execute("""select count(*) from wiki_event where ts>=? and ts<? and entity='revision'""",[lo,hi]).fetchone()[0]
    def page(self,s,page_id):
        self.authorize(s,'wiki')
        # Restricted to the observed event lineage. Never infer inactivity from missing evidence.
        data=self.c.execute("""select ts,entity,action,rev,title,ns,parent,nbytes,content_hash
          from observed_page_event where page_id=? and ts<? order by ts desc""",[page_id,s.at]).fetchall()
        if not data:raise NotAvailable('no observed state')
        if any(x[1]=='page' and x[2] not in ('create','create-page') for x in data):
            raise NotAvailable('complex lifecycle')
        revisions=[x for x in data if x[1]=='revision']
        if not revisions or len({(r[4],r[5]) for r in data})!=1:raise NotAvailable('ambiguous state')
        t,_,_,rev,title,ns,parent,n,digest=revisions[0]
        if not title or ns!=0 or (len(revisions)>1 and revisions[1][0]==t):raise NotAvailable('ambiguous or outside article scope')
        doc=self.c.execute("""select refs,status from document where rev=? and page=? and ts=? and parent=?
            and nbytes=? and digest=? and status in ('ok','empty')""",[rev,page_id,t,parent or 0,n,digest]).fetchall()
        if len(doc)!=1 or doc[0][0] is None:raise NotAvailable('no verified body')
        return rev,t,doc[0][0]
    def relations(self,s,page_id):
        rev=self.page(s,page_id)[0]
        return self.c.execute("select kind,target,pos from relation where rev=? order by pos",[rev]).fetchall()
    def text(self,s,page_id):
        import payload
        rev=self.page(s,page_id)[0]
        digest=self.c.execute("select digest from document where rev=? and page=?",[rev,page_id]).fetchone()[0]
        return payload.get(digest)
    def token(self,s,kind,key):
        if kind=='filings':value=self.filing(s,key)[0]
        elif kind=='wiki_doc':value=self.page(s,key)[0]
        elif kind=='day':value=self.traffic_date(s,key)[1]
        elif kind=='edited_activity':value=self.edit_window(s,*key)
        elif kind=='edits':
            lo,hi=key
            self.window(s,lo,hi)
            value=self.c.execute("""select max(ts),count(*) from wiki_event
                  where ts>=? and ts<? and entity='revision'""",[lo,hi]).fetchone()
        else:raise ValueError(kind)
        return (self.release,s.tenant,kind,key,value)
    def revalidate(self,s,prior):
        if prior[:2]!=(s.release,s.tenant):return False
        try:return self.token(s,prior[2],prior[3])==prior
        except (PermissionError,NotAvailable):return False
    def close(self):self.c.close()

class Publisher:
    """Durable global clock. Notifications are hints; direct reads see committed state."""
    def __init__(self,store):
        self.store=store
        self.path=P/'db'/('clock_'+uuid.uuid4().hex+'.sqlite')
        self.writer=sqlite3.connect(self.path)
        self.reader=sqlite3.connect(self.path)
        self.writer.execute('create table clock(seq integer primary key,at text,release text)')
        self.rx=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
        self.rx.bind(('127.0.0.1',0))
        self.rx.settimeout(5)
        self.tx=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
        self.queue=Queue()
        self.thread=Thread(target=self.pump,daemon=True)
        self.thread.start()
    def pump(self):
        while True:
            seq=self.queue.get()
            if seq is None:return
            start=perf_counter_ns()
            self.tx.sendto(f'{seq},{start}'.encode(),self.rx.getsockname())
    def publish(self,at):
        t=instant(at).isoformat()
        previous=self.reader.execute('select max(at) from clock').fetchone()[0]
        if previous and t<=previous:raise ValueError('nonmonotone publication')
        cur=self.writer.execute('insert into clock(at,release) values(?,?)',(t,self.store.release))
        self.writer.commit()
        mark=perf_counter_ns()
        self.queue.put(cur.lastrowid)
        return cur.lastrowid,mark
    def latest(self,tenant):
        item=self.reader.execute('select seq,at from clock order by seq desc limit 1').fetchone()
        if item is None:raise NotAvailable('no publication')
        return item[0],self.store.snapshot(tenant,item[1])
    def receive(self):
        packet=self.rx.recv(128)
        end=perf_counter_ns()
        seq,start=packet.decode().split(',')
        return int(seq),int(start),end
    def close(self):
        self.queue.put(None)
        self.thread.join(timeout=2)
        self.tx.close();self.rx.close()
        self.writer.close();self.reader.close()
