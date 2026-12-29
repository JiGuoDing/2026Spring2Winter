"""Request-bound tools and version metadata. No scoring data imported."""
from rules import *
import socket,threading,time
from time import perf_counter_ns as now
from collections import OrderedDict
def scope(p):return 'low' if p<355 else 'high'
def access(tenant):return ['low','high'] if tenant=='A' else ['low']
def deps(tool):
    if tool in ('markers','one','private'):
        return ['page:'+str(p) for p in {'markers':PROBE,'one':[12],'private':[75901582]}[tool]]
    return ['low','high']
def authorized(tenant,ds):
    return all((scope(int(x.split(':')[1])) if x.startswith('page:') else x) in access(tenant) for x in ds)
def read(db,m,t,tenant):
    if not authorized(tenant,deps(t)):return 'DENIED'
    base=" from pages where m=? and state='visible' and ns=0 "
    if t=='scope':
        return list(db.execute('select count(n),count(*)-count(n),coalesce(sum(n<=9),0),coalesce(sum(n<=9 and edits>0),0)'+base,(m,)).fetchone())
    if t in ('edits','screen'):
        rows=db.execute('select p,title,edits,n'+base+'and edits>0 order by p',(m,)).fetchall()
        if t=='edits':return [list(x[:3]) for x in rows]
        return [[list(x[:3]) for x in rows if x[3]!=None and x[3]<=9],[list(x[:3]) for x in rows if x[3]==None],len(rows)]
    if t in ('markers','one','private'):
        out=[]
        for dep in deps(t):
            p=int(dep[5:]);x=db.execute('select r,n'+base+'and p=?',(m,p)).fetchone()
            out.append([p,*(x or (None,None))])
        return out
    if t=='titles':return db.execute('select count(distinct title)'+base,(m,)).fetchone()[0]
    raise ValueError(t)
def metadata(db,m,ds):
    return {dep:(db.execute('select version from versions where m=? and dep=?',(m,dep)).fetchone() or ('absent',))[0] for dep in ds}
class Channel:
    """Datagrams are sent over a local socket pair, received on a separate thread."""
    def __init__(self,db,index):
        self.db=db;self.index=index;self.a,self.b=socket.socketpair();self.notes=[];self.events=[]
        self.done=threading.Event();self.current=None
        self.th=threading.Thread(target=self.listen,daemon=True);self.th.start()
    def listen(self):
        with self.b.makefile('rb') as f:
            for line in f:
                received=now();o=json.loads(line);o.update(received=received)
                self.notes.append(o);o['processed']=now();self.done.set()
    def publish(self,m,hold=False):
        prev=self.current
        ev=dict(m=m,prepared=now(),held=hold)
        # Read only version metadata here. No app policy receives the change set in advance.
        changes=[a for a, in self.db.execute('select x.dep from versions x left join versions y on y.dep=x.dep and y.m=? where x.m=? and (y.version is null or x.version!=y.version)',(prev,m))] if prev is not None else []
        assert self.db.execute('select 1 from pages where m=? limit 1',(m,)).fetchone()
        ev.update(data_ready=now())
        assert self.index.execute(f'select 1 from s{m} limit 1').fetchone()
        ev.update(index_ready=now())
        self.current=m
        ev.update(published=now(),changed=len(changes));self.events.append(ev)
        if prev is not None:
            self.pending=dict(m=m,deps=changes,controlled=hold,published=ev['published'])
            if not hold:self.send()
    def send(self):
        self.done.clear();obj=self.pending;obj['sent']=now()
        self.a.sendall((json.dumps(obj)+'\n').encode());self.pending=None
    def sync(self):
        if not self.done.wait(8):raise TimeoutError('notification')
    def close(self):
        self.a.close();self.th.join(5);self.b.close()
class Cache:
    def __init__(self,policy):
        self.policy=policy;self.store=OrderedDict();self.size=0;self.limit=1048576
    def lookup(self,k,db,m,ch,tenant,req):
        req.update(decision=now(),hit=False,reason='cold')
        req['observed']=[o['m'] for o in ch.notes if o.get('processed',float('inf'))<=req['decision']]
        if self.policy=='none':req['reason']='disabled';return
        if k not in self.store:return
        obj=self.store[k];ds=obj['deps']
        if not authorized(tenant,ds):req['reason']='denied';return
        req.update(candidate=obj['id'],old=obj['m'])
        if self.policy=='strict':ok=obj['m']==m
        elif self.policy=='notify':
            ok=not any(note['m'] in req['observed'] and note['m']>obj['m'] and set(note['deps']).intersection(ds) for note in ch.notes)
        else:
            req['check_start']=now();req['checked']=metadata(db,m,ds);req['check_end']=now()
            ok=req['checked']==obj['versions']
        req.update(hit=ok,reason=self.policy+('_accept' if ok else '_reject'))
        if ok:
            self.store.move_to_end(k)
            req.update(answer=obj['answer'],deps=ds,versions=obj['versions'],source=obj['m'],tool=obj['tool'],delivered=now())
    def save(self,k,req):
        if self.policy=='none' or req.get('answer') in (None,'DENIED') or req.get('failed'):return
        obj={i:req[i] for i in ('answer','id','deps','versions','m','tool')}
        size=len(json.dumps([k,obj],ensure_ascii=False).encode())
        if size>self.limit:return
        if k in self.store:self.size-=self.store.pop(k)['size']
        while self.store and self.size+size>self.limit:self.size-=self.store.popitem(last=False)[1]['size']
        self.store[k]=dict(**obj,size=size);self.size+=size
