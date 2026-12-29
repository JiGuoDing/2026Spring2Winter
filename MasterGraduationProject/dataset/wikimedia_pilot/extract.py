"""Stream the two local Wikimedia XML files. Never retain user names or comments."""
import sys,hashlib,sqlite3,py7zr,json
from pathlib import Path
from py7zr.io import Py7zIO,WriterFactory
from lxml import etree
from xml.parsers import expat
from datetime import datetime,timezone
from collections import Counter

ROOT=Path(__file__).resolve().parent
AUDIT=ROOT.parents[1]/'design/research/public_data_audit_20261224'
P=ROOT/'private'
DAY='2024-02-01'
END=DAY+'T06:00:00Z'
SHARDS=['10p354','75901582p75994485']
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def fresh(p):
    if p.exists():raise FileExistsError(p)
    return sqlite3.connect(p)
class Stream(Py7zIO):
    def __init__(self,db):
        self.db=db;self.pos=0;self.count=Counter();self.latest={}
        self.xml=etree.XMLPullParser(events=('end',),tag=('{*}revision','{*}page'),huge_tree=True,resolve_entities=False,no_network=True)
        self.check=expat.ParserCreate();self.check.StartElementHandler=self.start
        self.check.EndElementHandler=self.end;self.check.CharacterDataHandler=self.chars
        self.path=[];self.buf=[];self.rev={};self.verify={}
    def start(self,name,attrs):
        self.path.append(name);self.buf=[]
        if name=='revision':self.rev={}
    def chars(self,v):
        if self.path[-1] in ('id','timestamp','text') and (self.path[-1]!='text' or self.rev.get('timestamp','')<END):
            self.buf.append(v)
    def end(self,name):
        self.path.pop()
        if name=='id' and self.path[-1]=='page':self.pid=int(''.join(self.buf))
        if name in ('id','timestamp','text') and self.path[-1]=='revision':
            self.rev[name]=''.join(self.buf)
        if name=='revision' and self.rev['timestamp']<END:
            self.verify[int(self.rev['id'])]=(self.pid,self.rev['timestamp'],self.rev.get('text',''))
        self.buf=[]
    def write(self,data):
        data=bytes(data);self.pos+=len(data);self.check.Parse(data,False);self.xml.feed(data)
        for _,e in self.xml.read_events():
            if e.tag.endswith('page'):
                self.count['pages']+=1
                while e.getprevious() is not None:del e.getparent()[0]
                e.clear();continue
            self.count['revisions']+=1
            t=e.findtext('{*}timestamp')
            if t<END:
                pg=int(e.getparent().findtext('{*}id'));rid=int(e.findtext('{*}id'))
                node=e.find('{*}text');body='' if node is None else node.text or ''
                if self.verify.pop(rid)!=(pg,t,body):raise ValueError(('XML mismatch',rid))
                declared=int(node.get('bytes','-1')) if node is not None else -1
                digest=e.findtext('{*}sha1') or ''
                status='missing'
                if node is not None and node.get('deleted') is None and digest:
                    raw=body.encode()
                    status='ok' if raw else 'empty'
                    if len(raw)!=declared or int(digest,36)!=int(hashlib.sha1(raw).hexdigest(),16):
                        status='invalid' if raw else 'missing'
                self.count[status]+=1
                row=(pg,rid,t,int(e.findtext('{*}parentid') or 0),status,body if status in ('ok','empty') else None)
                if t<DAY:
                    old=self.latest.get(pg)
                    if old is None or (t,rid)>(old[2],old[1]):self.latest[pg]=row
                else:self.db.execute('insert into xml values(?,?,?,?,?,?)',row)
            e.clear()
        return len(data)
    def finish(self):
        self.check.Parse(b'',True);self.xml.close()
        if self.verify:raise ValueError('unmatched parser records')
        self.db.executemany('insert into xml values(?,?,?,?,?,?)',self.latest.values())
    def read(self,size=None):return b''
    def seek(self,offset,whence=0):return 0
    def flush(self):pass
    def size(self):return self.pos
class Sink(WriterFactory):
    def __init__(self,db):self.db=db
    def create(self,filename):self.f=Stream(self.db);return self.f
if __name__=='__main__':
    i=int(sys.argv[1]);p=AUDIT/'raw'/('enwiki-2026-12-01-p'+SHARDS[i]+'.xml.7z')
    digest=sha(p)
    assert any(line.split()[:1]==[digest] and line.split()[-1]==p.name for line in (AUDIT/'raw/SHA256SUMS').read_text().splitlines())
    db=fresh(P/f'xml{i}.db');db.execute('create table xml(page int,rev integer primary key,ts text,parent int,status text,body text)')
    sink=Sink(db)
    with py7zr.SevenZipFile(p) as z:
        size=z.list()[0].uncompressed
        assert len(z.list())==1 and size<11_000_000_000
        z.extractall(factory=sink)
    f=sink.f;f.finish();assert size==f.pos
    result=dict(file=p.name,sha256=digest,bytes=size,**f.count,prior_pages=len(f.latest),kept=db.execute('select count(*) from xml').fetchone()[0])
    db.commit();db.close()
    print(result);(P/f'xml{i}.json').write_text(json.dumps(result,indent=2))
