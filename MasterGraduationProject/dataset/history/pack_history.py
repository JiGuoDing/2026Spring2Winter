"""Portable block store, no external network. Run only against pinned single-stream archives."""
from node_audit import *
from redirect_source import classify
import ctypes as ct,lzma,sqlite3,xml.parsers.expat as expat,gzip
from collections import Counter
z=ct.CDLL('libzstd.so.1')
size=ct.c_size_t
for func,args in [('ZSTD_compressBound',[size]),('ZSTD_isError',[size]),
                  ('ZSTD_compress',[ct.c_void_p,size,ct.c_void_p,size,ct.c_int]),
                  ('ZSTD_decompress',[ct.c_void_p,size,ct.c_void_p,size])]:
    call=getattr(z,func);call.argtypes=args;call.restype=ct.c_uint if func=='ZSTD_isError' else size
def codec(raw,length=None):
    cap=length if length is not None else z.ZSTD_compressBound(len(raw))
    buf=ct.create_string_buffer(cap)
    n=z.ZSTD_compress(buf,cap,raw,len(raw),3) if length is None else z.ZSTD_decompress(buf,cap,raw,len(raw))
    if z.ZSTD_isError(n) or (length is not None and n!=length):raise IOError('invalid compressed block')
    return buf.raw[:n]
def chunks(p,m):
    assert digest(p)==m['sha256'] and p.stat().st_size==m['bytes']
    d=lzma.LZMADecompressor(format=lzma.FORMAT_RAW,filters=[dict(id=lzma.FILTER_LZMA2,dict_size=m['dict_size'])])
    remaining=m['packed'];n=0
    with p.open('rb') as f:
        f.seek(32)
        while not d.eof:
            b=b''
            if d.needs_input:
                b=f.read(min(65536,remaining))
                if not b:raise ValueError('truncated')
                remaining-=len(b)
            data=d.decompress(b,1048576);n+=len(data)
            if n>m['raw']:raise ValueError('too much data')
            if data:yield data
    assert remaining==0 and not d.unused_data and n==m['raw']
def run(job):
    preflight()
    spec=ROOT/'inputs'/(job+'.json')
    m=json.loads(spec.read_bytes())
    assert m['host']==socket.gethostname() and m['job']==job
    dest=ROOT/'shards'/job
    dest.mkdir(parents=True,exist_ok=False)
    db=dest/'index.sqlite'
    archive=ROOT/'inputs'/m['file']
    c=sqlite3.connect(str(db))
    c.executescript("""pragma cache_size=-150000;pragma temp_store=memory;
      create table revision(rev integer primary key,page integer,ts text,parent integer,bytes integer,status text,
         digest text,kind text,target text,fragment text,block integer,offset integer);
      create table block(id integer primary key,addr integer,compressed integer,raw integer,sha256 text);""")
    f=(dest/'body.zst').open('xb')
    payload=bytearray();cnt=Counter();pending=[]
    def flush():
        if not pending:return
        raw=bytes(payload);data=codec(raw)
        c.execute('insert into block values (?,?,?,?,?)',(cnt['blocks'],f.tell(),len(data),len(raw),hashlib.sha256(raw).hexdigest()))
        f.write(data);pending.clear();payload.clear();cnt['blocks']+=1
    parser=expat.ParserCreate();stack=[];buf=[];r={};page=0
    def start(name,attrs):
        stack.append(name);buf.clear()
        if name=='revision':r.clear()
        if name=='text':
            r['bytes']=int(attrs.get('bytes','-1'));r['hidden']='deleted' in attrs
    def char(s):
        if stack[-1] in ('id','text','sha1','timestamp','parentid'):buf.append(s)
    def end(name):
        nonlocal page
        stack.pop()
        if not stack:return
        if stack[-1]=='page' and name=='id':
            page=int(''.join(buf));cnt['pages']+=1
            assert m['lo']<=page<=m['hi']
        if stack[-1]=='revision' and name in ('id','text','sha1','timestamp','parentid'):r[name]=''.join(buf)
        buf.clear()
        if name!='revision':return
        cnt['total']+=1
        ts=r['timestamp'][:19].replace('T',' ')
        if ts>='2025-03-08':cnt['future']+=1;return
        status='missing';kind='missing';target=anchor=h=bid=pos=None
        if not r.get('hidden',True) and r.get('sha1'):
            raw=r['text'].encode()
            if len(raw)==r['bytes'] and int(hashlib.sha1(raw).hexdigest(),16)==int(r['sha1'],36):
                status='ok' if raw else 'empty'
                kind,target,anchor=classify(r['text'])
                h=r['sha1'];bid=cnt['blocks'];pos=len(payload);payload.extend(raw);pending.append(1)
                cnt['raw_text']+=len(raw)
                if len(payload)>=4<<20:flush()
            else:status='inconsistent'
        cnt[status]+=1
        if ts>='2024-12-01':cnt['window']+=1
        c.execute('insert into revision values(?,?,?,?,?,?,?,?,?,?,?,?)',(int(r['id']),page,ts,int(r.get('parentid') or 0),
           r.get('bytes'),status,h,kind,target,anchor,bid,pos))
    parser.StartElementHandler=start;parser.CharacterDataHandler=char;parser.EndElementHandler=end
    for data in chunks(archive,m):parser.Parse(data,False)
    parser.Parse(b'',True);flush();f.close()
    c.execute('create index page_time on revision(page,ts)')
    c.commit()
    assert c.execute('pragma quick_check').fetchone()[0]=='ok'
    assert c.execute('select count(*) from revision').fetchone()[0]==cnt['total']-cnt['future']
    # Independent read-back of every block in disk order.
    with (dest/'body.zst').open('rb') as g:
        for addr,n,length,h in c.execute('select addr,compressed,raw,sha256 from block order by id'):
            assert g.tell()==addr and hashlib.sha256(codec(g.read(n),length)).hexdigest()==h
        assert not g.read(1)
    # Export just the opening revision evidence. Keep same-second ties.
    with gzip.open(dest/'opening.tsv.gz','wt',encoding='utf8') as w:
        for row in c.execute("""select page,rev,ts,parent,bytes,status,digest,kind from revision
                join (select page,max(ts) ts from revision where ts<'2025-02-01' group by page) using(page,ts)
                order by page,rev"""):
            w.write('\t'.join('' if t is None else str(t) for t in row)+'\n')
            cnt['opening_rows']+=1
    cnt['pre_cutoff_pages']=c.execute('select count(distinct page) from revision').fetchone()[0]
    c.close()
    cnt['packed_text']=(dest/'body.zst').stat().st_size
    (dest/'stats.json').write_text(json.dumps(dict(source=m['file'],sha256=m['sha256'],counts=cnt),sort_keys=True))
    ack=record('body_'+job,list(dest.iterdir()),str(archive),'按修订核对原文并建立可随机读取的正文块和期初证据')
    print(json.dumps(dict(summary=cnt,ack=ack)),flush=True)
if __name__=='__main__':run(sys.argv[1])
