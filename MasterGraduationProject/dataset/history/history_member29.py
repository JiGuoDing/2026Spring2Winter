"""Read a single verified 7z member in bounded memory, never extracting to a path."""
import ctypes as ct,os,hashlib,re,gzip,json,base64,sys
import xml.parsers.expat as expat
from collections import Counter
from pathlib import Path

def unpack(path):
    lib=ct.CDLL('libarchive.so.13')
    ptr=ct.c_void_p
    def fn(name,result,*args):
        a=getattr(lib,'archive_'+name);a.argtypes=list(args);a.restype=result;return a
    start=fn('read_new',ptr);support=fn('read_support_format_7zip',ct.c_int,ptr)
    load=fn('read_open_filename',ct.c_int,ptr,ct.c_char_p,ct.c_size_t)
    advance=fn('read_next_header',ct.c_int,ptr,ct.POINTER(ptr))
    length=fn('entry_size',ct.c_int64,ptr)
    read=fn('read_data',ct.c_ssize_t,ptr,ptr,ct.c_size_t)
    free=fn('read_free',ct.c_int,ptr);error=fn('error_string',ct.c_char_p,ptr)
    a=start();assert a
    def verify(code):
        if code!=0:raise IOError(str(error(a))[:150])
    try:
        verify(support(a));verify(load(a,os.fsencode(path),1048576))
        ent=ptr();verify(advance(a,ct.byref(ent)));size=length(ent)
        assert 0<size<=150*10**9
        buf=ct.create_string_buffer(1048576);seen=0
        while True:
            n=read(a,buf,len(buf))
            if n<0:verify(n)
            if not n:break
            seen+=n;assert seen<=size
            yield buf.raw[:n]
        assert seen==size and advance(a,ct.byref(ent))==1
    finally:free(a)

def scan(chunks,targets):
    ids={r['page_id'] for r in targets}
    revs={r['rev']:r for r in targets}
    assert len(ids)==len(revs)==len(targets)
    counts=Counter();observed={};seen=set();stack=[]
    page={};revision={};buf=[];hit=False
    def start(name,attrs):
        nonlocal hit
        assert len(stack)<96
        parent=stack[-1] if stack else ''
        stack.append(name);buf.clear()
        if name=='page':
            page.clear();counts['pages']+=1
        elif name=='revision':
            revision.clear();hit=False;counts['revisions']+=1
        elif hit and parent=='revision' and name=='text':
            revision['size']=int(attrs.get('bytes',-1))
            revision['hidden']='deleted' in attrs
            revision['text_sha1']=attrs.get('sha1')
    def text(s):
        if len(stack)>=2 and (stack[-2]=='page' and stack[-1] in ('title','ns','id') or
                     stack[-2]=='revision' and (stack[-1]=='id' or hit and stack[-1] in ('parentid','timestamp','model','format','text','sha1'))):
            buf.append(s)
    def end(name):
        nonlocal hit
        assert stack.pop()==name
        parent=stack[-1] if stack else ''
        if parent=='page' and name in ('title','ns','id'):
            assert name not in page
            page[name]=''.join(buf)
            if name=='id' and int(page['id']) in ids:seen.add(int(page['id']))
        elif parent=='revision' and name=='id':
            v=int(''.join(buf))
            hit=v in revs
            if hit:revision['rev']=v
        elif parent=='revision' and hit and name in ('parentid','timestamp','model','format','sha1','text'):
            assert name not in revision
            revision[name]=''.join(buf)
        elif name=='revision' and hit:
            v=revision['rev']
            assert v not in observed
            t=revs[v];value=revision.get('text','').encode('utf8')
            m=dict(observed_owner=int(page['id']),observed_ns=int(page['ns']),observed_title=page['title'].replace(' ','_'),
                rev=v,parent=int(revision.get('parentid',0)),ts=revision.get('timestamp'),model=revision.get('model'),
                format=revision.get('format'),length=revision.get('size'),declared=revision.get('sha1'),
                text_digest=revision.get('text_sha1'),hidden=revision.get('hidden',True),bytes=len(value))
            if value and not m['hidden']:
                m.update(content=base64.b64encode(gzip.compress(value,compresslevel=4,mtime=0)).decode('ascii'),
                         sha256=hashlib.sha256(value).hexdigest())
            observed[v]=m;hit=False
        buf.clear()
    def reject(*args):raise ValueError('unexpected XML declaration')
    parser=expat.ParserCreate();parser.buffer_text=True;parser.buffer_size=65536
    parser.StartElementHandler=start;parser.EndElementHandler=end;parser.CharacterDataHandler=text
    parser.StartDoctypeDeclHandler=reject;parser.ExternalEntityRefHandler=reject
    for data in chunks:
        counts['xml_bytes']+=len(data)
        parser.Parse(data,False)
    parser.Parse(b'',True)
    assert counts['revisions'] and counts['pages'] and not stack
    return dict(counts=dict(counts),page_ids=sorted(seen),records=[observed[k] for k in sorted(observed)])

def serve(root,params,digest):
    assert __debug__
    path=root/params['path']
    assert path.resolve()==path and root in path.parents and path.stat().st_size==params['bytes']
    assert digest(path)==params['sha256']
    result=scan(unpack(path),params['targets'])
    print(json.dumps(result,separators=(',',':')))
