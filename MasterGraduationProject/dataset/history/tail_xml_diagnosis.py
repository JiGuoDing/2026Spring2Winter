"""Local read-only diagnosis of two signed revision pieces for page 4848272."""
from collections import Counter, defaultdict
import hashlib
import json
import lzma
import unicodedata
from base import D, P, R, source, sha
import xml.etree.ElementTree as xml

PAGE = 4848272
STOP = '2025-03-08'
OPEN = '2025-02-01'
START = '2024-12-01'
JOBS = ('tail29_002', 'tail29_001')
NS = '{http://www.mediawiki.org/xml/export-0.11/}'
OUT = R/'tail_diagnosis4848272.json'


def chunks(path, spec):
    # Same single LZMA2 stream contract as pack_history.chunks, portable on Windows.
    assert path.stat().st_size == spec['bytes'] and sha(path) == spec['sha256']
    coder = lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=[
        dict(id=lzma.FILTER_LZMA2, dict_size=spec['dict_size'])])
    stream = path.read_bytes()
    assert stream[:6] == bytes.fromhex('377abcaf271c')
    packed = stream[32:32+spec['packed']]
    assert len(packed) == spec['packed']
    n = 0
    while not coder.eof:
        block = coder.decompress(packed, 1 << 20)
        packed = b''
        assert not coder.needs_input
        n += len(block)
        assert n <= spec['raw']
        yield block
    assert not coder.unused_data and n == spec['raw']


def digest(data):
    return int.from_bytes(hashlib.sha1(data).digest(), 'big')


def variants(value):
    lf = value.replace('\r\n','\n').replace('\r','\n')
    for name, text in [('lf', lf), ('cr', lf.replace('\n','\r')), ('crlf',lf.replace('\n','\r\n')),
                       ('no_last_lf', lf.removesuffix('\n')), ('add_last_lf',lf+'\n'),
                       ('strip_bom', value.removeprefix('\ufeff')), ('add_bom','\ufeff'+value),
                       ('nfc',unicodedata.normalize('NFC',value)), ('nfd',unicodedata.normalize('NFD',value))]:
        yield name, text.encode()
    for codec in ('latin1','cp1252'):
        try:
            yield codec, value.encode(codec)
        except UnicodeEncodeError:
            pass


def check(job, anchor, seen, issues, periods, openings):
    proof = P/'tail29'/(job+'.proof')
    rec = json.loads(proof.read_bytes())
    spec = rec['spec']
    assert rec['state']=='verified' and spec['job']==job and spec['kind']=='revision_piece'
    assert spec['lo']==spec['hi']==PAGE and spec['file']==anchor['file'] and spec['sha256']==anchor['sha256']
    assert hashlib.sha256(json.dumps(spec,sort_keys=True).encode()).hexdigest()==anchor['spec_sha256']
    path = source(spec['file'])
    pull = xml.XMLPullParser(events=('start','end'))
    cnt = Counter()
    first, last = '9999',''
    root = page = None
    for i,block in enumerate(chunks(path, spec)):
        if i%1024==0:
            print(job, i, 'MiB',cnt['total'],len(issues),flush=True)
        pull.feed(block)
        for event,node in pull.read_events():
            if event=='start':
                if root is None:root=node
                if node.tag==NS+'page':
                    assert page is None
                    page=node
                continue
            if node.tag!=NS+'revision':continue
            assert int(page.findtext(NS+'id'))==PAGE
            rev = int(node.findtext(NS+'id'))
            assert rev not in seen
            seen.add(rev)
            ts = node.findtext(NS+'timestamp')[:19].replace('T',' ')
            cnt['total'] += 1
            if ts>=STOP:
                cnt['future']+=1
                page.remove(node)
                continue
            first, last = min(first,ts), max(last,ts)
            period = 'earlier' if ts<START else 'lead_in' if ts<OPEN else 'experiment'
            if ts>=START:
                cnt['window'] += 1
            body = node.find(NS+'text')
            code = node.findtext(NS+'sha1')
            hidden = body is not None and 'deleted' in body.attrib
            attr = body.get('sha1') if body is not None else None
            size = int(body.get('bytes','-1')) if body is not None else None
            value = (body.text or '') if body is not None else ''
            raw = value.encode()
            h = digest(raw)
            length_ok = len(raw)==size
            attr_ok = h==int(attr,36) if attr else None
            sha_ok = h==int(code,36) if code else None
            if body is None or hidden or not code:
                status = 'missing'
            elif not length_ok or not sha_ok:
                status = 'inconsistent'
            else:
                status = 'ok' if raw else 'empty'
            cnt[status]+=1
            if attr and not attr_ok:
                cnt['text_attr_mismatch']+=1
            if attr and code and int(attr,36)!=int(code,36):
                cnt['two_digests_disagree']+=1
            periods[period][status]+=1
            if ts<OPEN and (not openings or ts>=openings[0]['ts']):
                if openings and ts>openings[0]['ts']:
                    openings.clear()
                openings.append(dict(ts=ts,rev=rev,status=status,job=job))
            if status in ('missing','inconsistent'):
                reason = ('no_text' if body is None else 'deleted_text' if hidden else 'no_revision_sha1'
                          if not code else 'length_and_digest' if not length_ok and not sha_ok
                          else 'length_only' if not length_ok else 'digest_only')
                matches=[]
                if status=='inconsistent':
                    matches=[key for key,b in variants(value) if b!=raw and len(b)==size and digest(b)==int(code,36)]
                issues.append(dict(rev=rev,ts=ts,job=job,status=status,reason=reason,deleted=hidden,
                    declared=size,actual=len(raw),revision_sha1_matches=sha_ok,text_sha1_matches=attr_ok,
                    alternative_exact_matches=matches))
            page.remove(node)
    pull.close()
    assert root.tag==NS+'mediawiki' and len(root.findall(NS+'page'))==1
    for k in ('total','future','window','ok','empty','inconsistent','missing'):
        assert cnt[k]==rec['counts'].get(k,0), (job,k,cnt[k],rec['counts'].get(k))
    assert cnt['total']-cnt['future']==anchor['rows']
    print(job, first,last,dict(cnt),flush=True)
    return dict(job=job,file=spec['file'],sha256=spec['sha256'],proof_sha256=sha(proof),
                first_retained=first,last_retained=last,counts=dict(cnt))


def run():
    assert __debug__ and not OUT.exists()
    ref = R/'tail_split3108/4848272.json'
    report = json.loads(ref.read_bytes())
    assert report['page']==PAGE and report['stop_exclusive']==STOP and report['opening_exclusive']==OPEN
    anchors = {r['job']:r for r in report['sources']}
    periods = defaultdict(Counter)
    issues, openings, seen = [], [], set()
    results = [check(job,anchors[job],seen,issues,periods,openings) for job in JOBS]
    issues.sort(key=lambda r:(r['ts'],r['rev']))
    assert len(issues)==report['counts']['unreadable_body']
    assert sum(periods.values(), Counter())==Counter(report['statuses'])
    assert sorted(r['rev'] for r in openings)==sorted(r['rev'] for r in report['opening'])
    groups = {}
    for key in sorted(set(r['reason'] for r in issues)):
        chosen = [r for r in issues if r['reason']==key]
        groups[key] = dict(count=len(chosen),first=chosen[0]['ts'],last=chosen[-1]['ts'])
    result = dict(page=PAGE,join_sha256=sha(ref),script_sha256=sha(D/'tail_xml_diagnosis.py'),
        retained=report['unique_revisions'],window_start=START,opening_exclusive=OPEN,
        stop_exclusive=STOP,periods=periods,opening=openings,files=results,problems=groups,
        text_attr_valid_when_revision_sha1_absent=sum(not r['deleted'] and r['revision_sha1_matches'] is None
            and r['text_sha1_matches'] is True and r['actual']==r['declared'] for r in issues),
        exact_variant_matches=Counter(v for r in issues for v in r['alternative_exact_matches']),
        variants_tested=[k for k,_ in variants('a')],issues=issues,integrated=False,repaired=False)
    with OUT.open('x', encoding='utf8') as f:
        json.dump(result,f,indent=2,sort_keys=True)
        f.write('\n')
    print(groups,dict(periods),result['exact_variant_matches'],flush=True)


if __name__=='__main__':
    run()
