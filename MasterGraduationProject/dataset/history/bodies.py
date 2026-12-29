"""Parse verified public histories in a streaming sink. No contributor data retained."""
from base import *
import sqlite3,re,py7zr
from py7zr.io import Py7zIO,WriterFactory
from lxml import etree
from backports import zstd
from collections import Counter

END='2025-03-08'
def connect(path):
    c=sqlite3.connect(path)
    c.executescript("""
        create table if not exists body(digest text primary key, nbytes integer not null, payload blob not null) without rowid;
        create table if not exists version(rev integer primary key,page integer,ts text,parent integer,
          status text,digest text,nbytes integer,origin text);
        create table if not exists loaded(origin text primary key,checksum text,rows integer);
    """)
    return c

class Stream(Py7zIO):
    def __init__(self,c,name,chosen):
        self.name=name
        self.c=c
        self.chosen=chosen
        self.n=0
        self.xml=etree.XMLPullParser(events=('end',),tag=('{*}revision','{*}page'),
                     huge_tree=True,resolve_entities=False,no_network=True)
        self.stats=Counter()
    def write(self,data):
        self.n+=len(data)
        self.xml.feed(bytes(data))
        for _,e in self.xml.read_events():
            parent=e.getparent()
            if e.tag.endswith('page'):
                self.stats['pages']+=1
                while e.getprevious() is not None:del parent[0]
            else:
                page=int(parent.findtext('{*}id'))
                ts=e.findtext('{*}timestamp')
                self.stats['revisions']+=1
                if ts<END and (self.chosen is None or page in self.chosen):
                    self.keep(e,page,ts)
                elif ts>=END:self.stats['future']+=1
            e.clear()
        return len(data)
    def keep(self,e,page,ts):
        rid=int(e.findtext('{*}id'))
        par=int(e.findtext('{*}parentid') or 0)
        text=e.find('{*}text')
        dig=e.findtext('{*}sha1') or ''
        status='missing';n=None;token=None
        if text is not None and text.get('deleted') is None and dig:
            b=(text.text or '').encode()
            n=len(b)
            if int(text.get('bytes','-1'))==n and int(hashlib.sha1(b).hexdigest(),16)==int(dig,36):
                status='ok' if n else 'empty'
                token=dig
                if not self.c.execute('select 1 from body where digest=?',(dig,)).fetchone():
                    self.c.execute('insert into body values (?,?,?)',(dig,n,zstd.compress(b,level=2)))
            else:status='inconsistent'
        self.stats[status]+=1
        row=(rid,page,ts[:19].replace('T',' '),par,status,token,n,self.name)
        try:self.c.execute('insert into version values(?,?,?,?,?,?,?,?)',row)
        except sqlite3.IntegrityError:
            if self.c.execute('select * from version where rev=?',(rid,)).fetchone()[:-1]!=row[:-1]:raise
            self.stats['duplicates']+=1
        if self.stats['revisions']%10000==0:ensure_space(145)
    def size(self):return self.n
    def flush(self):pass
    def read(self,size=None):return b''
    def seek(self,offset,whence=0):return 0

class Sink(WriterFactory):
    def __init__(self,c,name,chosen):self.args=(c,name,chosen)
    def create(self,filename):
        self.stream=Stream(*self.args)
        return self.stream

def ingest(name,chosen=None,part='bootstrap'):
    row=next(r for r in inventory() if r['file']==name)
    path=source(name)
    assert valid(path,row)
    ensure_space()
    c=connect(P/'text'/(part+'.sqlite'))
    if c.execute('select 1 from loaded where origin=?',(name,)).fetchone():
        c.close();return
    c.execute('begin')
    sink=Sink(c,name,chosen)
    with py7zr.SevenZipFile(path) as z:
        items=z.list()
        assert len(items)==1 and items[0].uncompressed<50*10**9
        z.extractall(factory=sink)
    f=sink.stream;f.xml.close()
    assert f.n==items[0].uncompressed
    count=c.execute('select count(*) from version where origin=?',(name,)).fetchone()[0]
    c.execute('insert into loaded values (?,?,?)',(name,row['official_sha256'],count))
    c.commit()
    c.close()
    js(P/'text'/(part+'-'+name+'.json'),dict(file=name,rows=count,stats=dict(f.stats),bytes=f.n))
    print(now(),name,count,dict(f.stats),flush=True)

if __name__=='__main__':
    for filename in sys.argv[1:]:ingest(filename)
