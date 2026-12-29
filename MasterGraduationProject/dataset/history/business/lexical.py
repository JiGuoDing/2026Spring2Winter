"""Source tokens only. Offsets are Unicode code point indices in the exact UTF-8 revision."""
import re
PAIR=re.compile(r'\[\[([^\[\]\n{}]+)\]\]')
MASK=re.compile(r'<!--.*?(?:-->|\Z)|<(nowiki|pre|source|syntaxhighlight|code|math)(?=[\s/>])(?:[^"\'<>]|"[^"]*"|\'[^\']*\')*>',re.I|re.S)
REF=re.compile(r"""<ref(?=[\s/>])(?:[^"'<>]|"[^"]*"|'[^']*')*>""",re.I)
def scan(text):
    at=0
    pieces=[]
    while m:=MASK.search(text,at):
        pieces.append(text[at:m.start()])
        at=m.end()
        if m[1] and not m[0][:-1].rstrip().endswith('/'):
            close=re.compile(r'</'+m[1]+r'\s*>',re.I).search(text,at)
            if close is None:return None
            at=close.end()
        elif m[1] is None and not m[0].endswith('-->'):return None
        pieces.append(' '*(at-m.start()))
    clean=''.join(pieces)+text[at:]
    assert len(clean)==len(text)
    found=[('ref','',m.start(),m.end()) for m in REF.finditer(clean)]
    for m in PAIR.finditer(clean):
        raw=m[1].split('|',1)[0].strip()
        if raw.lower().startswith('category:'):
            kind='category'
            raw=raw[9:]
        else:
            kind='link'
            raw=raw.split('#',1)[0]
        if not raw.strip() or any(x in raw for x in ':<>#'):continue
        token='_'.join(raw.replace('_',' ').split())
        if token:found.append((kind,token,m.start(),m.end()))
    return found
