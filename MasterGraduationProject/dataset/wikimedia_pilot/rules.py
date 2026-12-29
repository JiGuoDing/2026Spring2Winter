"""Bounded enwiki laboratory. Timestamps are UTC, exclusive at right endpoint."""
import re,hashlib,json,sqlite3
from collections import Counter
from datetime import datetime,timedelta
from extract import P
BASE=datetime(2024,2,1)
STARTS=(0,180)
POINTS=(0,30,60,90,180,210,240,270)
PROBE=(12,305,75901582)
def at(m):return str(BASE+timedelta(minutes=m))
def key(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def ro(path):return sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)
def write(path,obj):
    with path.open('x',encoding='utf8') as f:json.dump(obj,f,ensure_ascii=False,indent=2)
# Explicit lexical measure, not rendered citations. Quoted attribute values may contain >.
END=r"""(?:[^"'<>]|"[^"]*"|'[^']*')*>"""
TOKEN=re.compile(r'<!--.*?(?:-->|\Z)|<nowiki(?=[\s/>])'+END+r'|</nowiki\s*>|<ref(?=[\s/>])'+END,re.S|re.I)
def refs(text):
    off=False;n=0
    for m in TOKEN.finditer(text):
        t=m[0].lower()
        if t.startswith('</'):off=False
        elif t.startswith('<nowiki') and not t[:-1].rstrip().endswith('/'):off=True
        elif not off and t.startswith('<ref'):n+=1
    return n
# Independent character scanner for the same restricted lexical definition.
def recount(text):
    i=n=0;skip=False
    while (i:=text.find('<',i))!=-1:
        if text.startswith('<!--',i):
            j=text.find('-->',i+4)
            if j==-1:break
            i=j+3;continue
        if t:=re.compile(r'</nowiki\s*>',re.I).match(text,i):
            i=t.end();skip=False;continue
        t=re.compile(r'<(ref|nowiki)(?=[\s/>])',re.I).match(text,i)
        if not t:i+=1;continue
        quote=None
        for j in range(t.end(),len(text)):
            c=text[j]
            if quote:
                if c==quote:quote=None
            elif c in '"\x27':quote=c
            elif c=='<':break
            elif c=='>':
                if t[1].lower()=='nowiki':
                    if not text[i:j].rstrip().endswith('/'):skip=True
                elif not skip:n+=1
                i=j;break
        i+=1
    return n
def fixtures():
    for n in (0,8,9,10):
        s='<!--<ref>--><nowiki><ref name="a"/></nowiki></ref><references/>'+('<ReF name="x>y" />'*n)
        assert refs(s)==recount(s)==n
    assert refs('')==recount('')==0
    assert refs('<ref>a</ref><ref name="b"/><nowiki/><ref/>')==recount('<ref>a</ref><ref name="b"/><nowiki/><ref/>')==3
if __name__=='__main__':fixtures()
