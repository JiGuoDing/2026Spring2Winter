"""Read a single known history archive on Linux without unpacking to disk."""
import lzma,sqlite3,xml.parsers.expat as expat,sys,re,zlib,hashlib,os,json,shutil
from collections import Counter
from pathlib import Path
from gzip import open as gz
def chunks(filename):
    # Both pinned archives have a single raw LZMA2 stream (property 0x14, packpos 0).
    packed,expected={'enwiki-2026-12-01-p10p354.xml.7z':(15764122,9982519047),
        'enwiki-2026-12-01-p75901582p75994485.xml.7z':(90101356,10509479996)}[filename]
    d=lzma.LZMADecompressor(format=lzma.FORMAT_RAW,filters=[dict(id=lzma.FILTER_LZMA2,dict_size=4194304)])
    total=0
    with open(filename,'rb') as f:
        f.seek(32)
        while not d.eof:
            data=b''
            if d.needs_input:
                data=f.read(min(65536,packed))
                if not data:raise ValueError('truncated')
                packed-=len(data)
            chunk=d.decompress(data,1048576)
            total+=len(chunk)
            if chunk:yield chunk
    assert not packed and not d.unused_data and total==expected

exclude=re.compile(r'<!--.*?(?:-->|\Z)|<nowiki(?:\s[^>]*?)?/>|<nowiki(?:\s[^>]*)?>.*?(?:</nowiki\s*>|\Z)',re.S|re.I)
ref=re.compile(r'<ref(?=[\s/>])(?:[^"\'>]|"[^"]*"|\'[^\']*\')*>',re.I)
edges=re.compile(r'\[\[([^\[\]\n|#]+)(?:#[^\n|\]]*)?(?:\|[^\n\]]*)?\]\]')
def run(filename,expected):
    assert shutil.disk_usage('.').free>200*10**9
    assert hashlib.sha256(Path(filename).read_bytes()).hexdigest()==expected
    dbfile=filename+'.sqlite'
    assert not Path(dbfile).exists()
    c=sqlite3.connect(dbfile+'.building')
    c.executescript("""
    pragma cache_size=-524288;
    create table if not exists content(digest text primary key,body blob);
    create table if not exists revision(rev integer primary key,page integer,ts text,parent integer,bytes integer,status text,digest text,refs integer);
    create table if not exists relation(rev integer,kind text,target text,pos integer);
    """)
    parser=expat.ParserCreate()
    cnt=Counter()
    stack=[];buf=[];r={};page=0
    def start(n,attrs):
        stack.append(n)
        buf.clear()
        if n=='revision':r.clear()
        if n=='text':
            r['n']=int(attrs.get('bytes','-1'))
            r['suppressed']='deleted' in attrs
    def data(s):
        if stack[-1] in ('timestamp','parentid','id','text','sha1'):buf.append(s)
    def end(n):
        nonlocal page
        stack.pop()
        if not stack:return
        if stack[-1]=='page' and n=='id':
            page=int(''.join(buf));cnt['pages']+=1
        if stack[-1]=='revision' and n in ('id','parentid','timestamp','text','sha1'):r[n]=''.join(buf)
        buf.clear()
        if n!='revision':return
        cnt['total']+=1
        ts=r['timestamp'][:19].replace('T',' ')
        if ts>='2025-03-08':
            cnt['future']+=1
            return
        rev=int(r['id'])
        status='missing';key=None;refs=None
        if r.get('sha1') and not r.get('suppressed',True):
            raw=r['text'].encode()
            if len(raw)==r['n'] and int(hashlib.sha1(raw).hexdigest(),16)==int(r['sha1'],36):
                status='ok' if raw else 'empty'
                key=r['sha1']
                if not c.execute('select 1 from content where digest=?',(key,)).fetchone():
                    c.execute('insert into content values (?,?)',(key,zlib.compress(raw,1)))
                if ts>='2024-12-01':
                    visible=exclude.sub(lambda m:' '*len(m.group()),r['text'])
                    refs=len(ref.findall(visible))
                    def links():
                        for m in edges.finditer(visible):
                            label=m[1].strip().replace(' ','_')
                            if label.lower().startswith('category:'):yield rev,'category',label[9:],m.start()
                            elif ':' not in label and label:yield rev,'link',label,m.start()
                    c.executemany('insert into relation values(?,?,?,?)',links())
            else:status='inconsistent'
        cnt[status]+=1
        c.execute('insert into revision values(?,?,?,?,?,?,?,?)',(rev,page,ts,int(r.get('parentid') or 0),r.get('n'),status,key,refs))
        if cnt['total']%50000==0:print(dict(cnt),flush=True)
    parser.CharacterDataHandler=data;parser.StartElementHandler=start;parser.EndElementHandler=end
    for chunk in chunks(filename):parser.Parse(chunk,False)
    parser.Parse(b'',True)
    c.execute('create index rev_asof on revision(page,ts)')
    c.execute('create index rel on relation(rev)')
    c.commit()
    assert c.execute('pragma quick_check').fetchone()[0]=='ok'
    cnt['unique'],cnt['unique_bytes']=c.execute('select count(*),sum(length(body)) from content').fetchone()
    cnt['edges']=c.execute('select count(*) from relation').fetchone()[0]
    with gz(filename+'.tsv.gz','wt',encoding='utf8') as f:
        for row in c.execute("select * from revision where ts >= '2024-12-01'"):
            f.write('\t'.join('' if x is None else str(x) for x in row)+'\n')
    with gz(filename+'.rel.gz','wt',encoding='utf8') as f:
        for rev,typ,target,pos in c.execute('select * from relation'):
            f.write(f"{rev}\t{typ}\t{target.replace(chr(9),'_').replace(chr(13),'_')}\t{pos}\n")
    c.close()
    os.rename(dbfile+'.building',dbfile)
    Path(filename+'.json').write_text(json.dumps(dict(source=filename,sha256=expected,counts=cnt),indent=2))
    print(dict(cnt),flush=True)
if __name__=='__main__':run(*sys.argv[1:])
