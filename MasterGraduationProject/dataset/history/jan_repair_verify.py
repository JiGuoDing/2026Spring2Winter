"""Read-only January 2025 source-block validator. No downloads, writes or body exports.

load_targets() checks the fixed page/index receipts and resolves the 425 titles for
which the page table did not have the expected revision. verify_block(raw, subset)
takes one complete bzip2 block and the selected targets assigned to that block.
BlockError indicates broken input framing. Individual page failures return records.
"""
import bz2
from collections import defaultdict
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
from xml.etree import ElementTree as ET

from redirect_source import classify

RECEIPT = '1348ffd77e11bd52086fe916e7250d5fdbd08b8ad6731a46fbea6ecef99e3070'
CLASSIFIER = 'a69549aa93ad96caf1679ad26debbbb199cc97bc9037d69fd06677212e8a9901'
MAX_COMPRESSED = 16 << 20
MAX_XML = 64 << 20
MAX_ELEMENTS = 150000
MAX_DEPTH = 64


class BlockError(ValueError):
    """The downloaded block cannot be safely parsed as complete source records."""


def _event_facts(targets, report, db, path, require):
    # Reconstruct exactly the ordered evidence bound by tail_title_events3108.
    wanted = [x['rev'] for x in targets.values() if x['title_source']=='event']
    require(len(wanted)==len(set(wanted))==425, 'unexpected event count')
    rows = db.execute("""with wanted as (select unnest(?)::bigint as rev)
        select page_id,rev,parent,ts,nbytes,content_hash,ns,title,source_row
        from read_parquet(?) e join wanted using(rev)
        where e.entity='revision' and e.action='create' order by page_id,rev""",
        [wanted,str(path)]).fetchall()
    require(len(rows)==len({r[0] for r in rows})==425, 'ambiguous event evidence')
    moves = {r['page_id']:r for r in report['moves']}
    proof = []
    for pid,rev,parent,stamp,n,digest,ns,title,source_row in rows:
        target = targets[pid]
        require(target['title_source']=='event' and ns==0 and digest and
                (rev,parent,str(stamp),n)==(target['rev'],target['parent'],target['ts'],target['nbytes']),
                'wrong event owner, time, revision or size')
        indexed = target['title']
        direct = title.replace(' ','_')==indexed
        entry = dict(page_id=pid,rev=rev,parent=parent,ts=str(stamp),nbytes=n,content_hash=digest,
                     revision_title=title,indexed_title=indexed,source_row=source_row,direct=direct)
        if not direct:
            move = moves.pop(pid)
            require(move['move_title'].replace(' ','_')==indexed and
                    all(move[key]==value for key,value in entry.items()),'unexplained title difference')
            entry = move
            target['title_source'] = 'event_then_move'
        target['expected_digest'] = digest
        proof.append(entry)
    encoded = json.dumps(proof,sort_keys=True,separators=(',',':')).encode()
    require(not moves and hashlib.sha256(encoded).hexdigest()==report['evidence_rows_sha256'],
            'event evidence digest')


def load_targets():
    """Build once per batch. Returned target maps contain metadata only."""
    from tail_january import D, R, WORK, duckdb, pin, read, require
    from tail_title_events import by_page, decode
    pins = {}
    report = read(R/'tail_title_events3108.json',pins,RECEIPT)
    pin(D/'redirect_source.py',pins,CLASSIFIER)
    def bound(path):
        return pin(path,pins,report['inputs'][path.relative_to(D).as_posix()])
    for script in ['tail_title_events.py','tail_january.py']:
        bound(D/script)
    source = by_page(bound(WORK/'january_targets.csv.gz'))
    index = by_page(bound(WORK/'january_offsets.csv.gz'))
    require(source.keys()==index.keys() and len(source)==30997, 'target/index mismatch')
    result = {}
    for pid, row in source.items():
        offset = index[pid]
        title = decode(offset['title'])
        require(title and row['rev']==offset['rev'] and (not row['title'] or row['title']==title),
                'title or revision mismatch')
        start = int(offset['start'])
        end = int(offset['end_inclusive']) if offset['end_inclusive'] else None
        require(start>=0 and (end is None or start<=end<start+MAX_COMPRESSED), 'offsets')
        result[pid] = dict(page_id=pid,rev=int(row['rev']),parent=int(row['jan_parent'] or 0),
                           ts=row['jan_ts'],nbytes=int(row['jan_bytes']),title=title,
                           title_source='roster' if row['title'] else 'event',expected_digest=None,
                           index=offset['index'],xml=offset['xml'],start=start,end_inclusive=end)
    del source,index
    path = bound(D/'private/events/2025-01.parquet')
    with duckdb.connect(config={'threads':1,'memory_limit':'320MB','temp_directory':''}) as db:
        _event_facts(result,report,db,path,require)
    return result


def _decompress(raw, terminal):
    if not isinstance(raw,bytes) or not raw or len(raw)>MAX_COMPRESSED:
        raise BlockError('compressed_size')
    try:
        decoder = bz2.BZ2Decompressor()
        data = decoder.decompress(raw,max_length=MAX_XML+1)
        if len(data)>MAX_XML:
            raise BlockError('expanded_size')
        if not decoder.eof:
            raise BlockError('truncated_bzip2')
        if decoder.unused_data:
            # Some final ranges end in an additional stream for the XML footer.
            if not terminal:
                raise BlockError('extra_bzip2_data')
            tail = bz2.BZ2Decompressor()
            footer = tail.decompress(decoder.unused_data,max_length=1024)
            if not tail.eof or tail.unused_data or footer.strip()!=b'</mediawiki>':
                raise BlockError('unexpected_terminal_stream')
            data += footer
    except (OSError,EOFError) as error:
        raise BlockError('invalid_bzip2') from error
    return data


def _parse(data):
    # Reject declarations that could resolve named entities. Handle a partial
    # outer mediawiki wrapper only. Never extract complete-looking page fragments
    # from a truncated or malformed XML source.
    if b'\0' in data or b'<!DOCTYPE' in data or b'<!ENTITY' in data:
        raise BlockError('forbidden_xml_declaration')
    data = data.removeprefix(b'\xef\xbb\xbf').strip() if hasattr(data,'removeprefix') else data.strip()
    data = re.sub(rb'^<\?xml\s+[^?]*\?>\s*',b'',data,count=1)
    opening = re.match(rb'^<mediawiki(?:\s[^<>]*)?>',data)
    if opening:
        data = data[opening.end():]
    if data.endswith(b'</mediawiki>'):
        data = data[:-len(b'</mediawiki>')]
    # Feed bounded chunks so deeply nested markup or a flood of short elements
    # cannot allocate an unbounded tree before the checks.
    parser = ET.XMLPullParser(events=('start','end'))
    depth = elements = 0
    root = None
    try:
        parser.feed(b'<source>')
        for offset in range(0,len(data),131072):
            parser.feed(data[offset:offset+131072])
            for event,node in parser.read_events():
                if event=='start':
                    elements += 1
                    depth += 1
                    if elements>MAX_ELEMENTS or depth>MAX_DEPTH:
                        raise BlockError('xml_structure_limit')
                    if depth==1:
                        root = node
                    if node.tag.startswith('{'):
                        ns, local = node.tag.split('}',1)
                        if not re.fullmatch(r'\{https?://www\.mediawiki\.org/xml/export-\d+\.\d+/',ns):
                            raise BlockError('unknown_xml_namespace')
                        node.tag = local
                else:
                    depth -= 1
        parser.feed(b'</source>')
        parser.close()
        for event,_ in parser.read_events():
            if event!='end':
                raise BlockError('unexpected_xml_content')
    except (ET.ParseError,UnicodeError,LookupError) as error:
        raise BlockError('malformed_xml') from error
    if root is None or (root.text or '').strip():
        raise BlockError('missing_xml_root')
    pages = []
    for i,node in enumerate(root):
        if (node.tail or '').strip():
            raise BlockError('unexpected_xml_text')
        if node.tag=='page':
            pages.append(node)
        elif i!=0 or node.tag!='siteinfo':
            raise BlockError('unexpected_xml_record')
    if not pages:
        raise BlockError('missing_page_elements')
    return pages


class _PageIssue(Exception):
    pass


def _one(node,name,optional=False):
    matches = node.findall(name)
    if optional and not matches:
        return None
    if len(matches)!=1:
        raise _PageIssue('missing_'+name if not matches else 'multiple_'+name)
    return matches[0]


def _value(node,name):
    value = _one(node,name)
    if len(value) or 'deleted' in value.attrib or not value.text:
        raise _PageIssue('invalid_'+name)
    return value.text


def _uint(text,field):
    if not isinstance(text,str) or not re.fullmatch(r'[0-9]{1,20}',text):
        raise _PageIssue('invalid_'+field)
    return int(text)


def _sha1(text):
    if not isinstance(text,str) or not re.fullmatch('[0-9a-z]{1,31}',text):
        raise _PageIssue('invalid_sha1')
    return int(text,36)


def _verify_page(page, target, out):
    if _uint(_value(page,'id'),'page_id')!=out['page_id']:
        raise _PageIssue('page_id_mismatch')
    if _value(page,'ns')!='0':
        raise _PageIssue('namespace_mismatch')
    # ElementTree decodes text once. Index titles are already decoded by load_targets.
    if _value(page,'title').replace(' ','_')!=target['title'].replace(' ','_'):
        raise _PageIssue('title_mismatch')
    marker = page.find('redirect') is not None
    revision = _one(page,'revision')
    if _uint(_value(revision,'id'),'rev')!=out['rev']:
        raise _PageIssue('revision_mismatch')
    parent = _one(revision,'parentid',optional=True)
    pid = 0 if parent is None else _uint(_value(revision,'parentid'),'parentid')
    if pid!=out['parent'] or pid==out['rev']:
        raise _PageIssue('parent_mismatch')
    stamp = _value(revision,'timestamp')
    if not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ', stamp):
        raise _PageIssue('invalid_timestamp')
    try:
        datetime.fromisoformat(stamp[:-1])
    except ValueError:
        raise _PageIssue('invalid_timestamp') from None
    if stamp[:-1].replace('T',' ')!=out['ts'] or stamp>='2025-02-01':
        raise _PageIssue('timestamp_mismatch')
    if _value(revision,'model')!='wikitext':
        raise _PageIssue('model_mismatch')
    if revision.find('format') is not None and _value(revision,'format')!='text/x-wiki':
        raise _PageIssue('format_mismatch')
    text = _one(revision,'text')
    if 'deleted' in text.attrib:
        raise _PageIssue('deleted_text')
    if len(text) or not text.text:
        raise _PageIssue('invalid_text')
    body = text.text.encode('utf8')
    if len(body)!=_uint(text.get('bytes'),'bytes') or len(body)!=out['nbytes']:
        raise _PageIssue('length_mismatch')
    digest = _value(revision,'sha1')
    actual = int.from_bytes(hashlib.sha1(body).digest(),'big')
    if _sha1(digest)!=actual:
        raise _PageIssue('sha1_mismatch')
    if text.get('sha1') is not None and _sha1(text.get('sha1'))!=actual:
        raise _PageIssue('text_sha1_mismatch')
    expected = target.get('expected_digest')
    if expected is not None and _sha1(expected)!=actual:
        raise _PageIssue('event_digest_mismatch')
    kind = classify(text.text)[0]
    out.update(kind=kind,digest=digest,raw_sha256=hashlib.sha256(body).hexdigest(),
               event_digest_verified=expected is not None)
    if marker:
        raise _PageIssue('redirect_marker')
    if kind!='no_directive':
        raise _PageIssue('directive_'+kind)
    out.update(quality='ok',verified=True,reason='ok')


def verify_block(raw: bytes, targets: dict) -> list:
    """Return one metadata row for each expected ID, sorted by ID. No partial XML recovery.

    Identity fields always identify the requested revision. Failed rows do not
    attest to any observed value. Only verified=True admits a normal text body.
    """
    terminal = bool(targets) and all('end_inclusive' in target and target['end_inclusive'] is None
                                     for target in targets.values())
    pages = _parse(_decompress(raw,terminal))
    found = defaultdict(list)
    for page in pages:
        # Locate possible rows even with repeated ID fields, then reject the
        # ambiguous page locally. Contributor and revision IDs are never page IDs.
        possible = {int(x.text) for x in page.findall('id') if re.fullmatch(r'[0-9]{1,20}',x.text or '')}
        for pid in possible:
            if pid in targets:
                found[pid].append(page)
    result = []
    for pid,target in sorted(targets.items()):
        row = dict(page_id=pid,rev=target['rev'],ts=target['ts'],parent=target['parent'],
                   nbytes=target['nbytes'],quality='review',digest=None,kind='unknown',
                   verified=False,reason=None,raw_sha256=None,event_digest_verified=False)
        try:
            if target.get('page_id',pid)!=pid:
                raise _PageIssue('target_id_mismatch')
            if not found[pid]:
                raise _PageIssue('page_not_in_block')
            if len(found[pid])!=1:
                raise _PageIssue('duplicate_page')
            _verify_page(found[pid][0],target,row)
        except _PageIssue as reason:
            row['reason'] = str(reason)
        result.append(row)
    return result
