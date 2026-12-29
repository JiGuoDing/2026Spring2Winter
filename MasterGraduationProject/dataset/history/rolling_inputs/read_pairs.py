"""Read-only, stdin-only gpu04 probe. build.py supplies the signed decoder and lexical functions."""
from collections import defaultdict
import json
import os
from pathlib import Path
import pwd
import socket
import sqlite3
import sys
import zipfile

assert __debug__ and str(Path.cwd()) == ROOT and socket.gethostname() == "gpu04"
assert pwd.getpwuid(os.getuid()).pw_name == "jgd" and os.nice(0) >= 15
assert os.getloadavg()[0] < len(os.sched_getaffinity(0))
for name, digest in FILES.items():
    path = Path(name)
    assert path.absolute() == path.resolve() and path.stat().st_uid == os.getuid()
    with path.open("rb") as stream:
        assert hashlib.file_digest(stream, "sha256").hexdigest() == digest, name
runtime = Path("runtime/python313")
wheel, = (k for k in FILES if k.endswith(".whl"))
with zipfile.ZipFile(wheel) as zf:
    for entry in zf.infolist():
        if not entry.is_dir():
            assert (runtime / entry.filename).read_bytes() == zf.read(entry)
sys.path.insert(0, str(runtime.resolve()))
import duckdb

c = duckdb.connect(":memory:", config={"threads": 1, "memory_limit": "384MB",
                                      "max_temp_directory_size": "0B"})
def rows(sql):
    return c.execute(sql).fetchall()

events = rows("FROM 'febdays540/edits.parquet' ORDER BY page_id,ts,rev")
assert len(events) == len({r[1] for r in events}) == 1893
initial = rows("FROM 'bizpairs420/pairs.parquet' ORDER BY page_id,ts,rev")
sizes = {r: b for _, r, _, _, b in rows("FROM 'bizmore420/edit_size.parquet'")}
assert len(initial) == len(sizes) == 728
# Filter the one missing day before any join. Do not scan the entire event series.
gap = rows("""SELECT e.page_id,e.rev,e.ts,e.parent,v.nbytes,v.content_hash
    FROM 'partitions/events/2025-01.parquet' v
    JOIN 'febdays540/edits.parquet' e USING (page_id,rev,ts,parent)
    JOIN 'bizsource420/pages.parquet' p ON p.page_id=v.page_id AND p.title=v.title
    WHERE v.ts >= TIMESTAMP '2025-01-31' AND v.ts < TIMESTAMP '2025-02-01'
      AND v.ns=0 AND v.entity='revision'""")
assert len(gap) == 31 and {row[:4] for row in gap} == {e for e in events if str(e[2])[:10]=="2025-01-31"}
sizes.update({r:b for i,r,t,p,b,h in gap})
hashes = {r:h for i,r,t,p,b,h in gap}
facts = {r:(i,b,h,n) for i,r,b,h,n in rows("""SELECT p.page_id,p.rev,p.nbytes,s.source_digest,s.ref_count
    FROM 'bizsource420/pages.parquet' p JOIN 'bizsource420/sources.parquet' s USING (page_id,rev)
    WHERE p.body='text_checked' AND s.ref_count IS NOT NULL""")}
feb = {}
for i,r,t,p,old,state,b,h,n in rows("""SELECT page_id,rev,ts,parent,previous_state,state,nbytes,
          source_digest,ref_count FROM 'febversions540/versions.parquet'
          WHERE ts < TIMESTAMP '2025-02-27' ORDER BY ts,rev"""):
    feb[r]=(i,t,p,old,state)
    if state == "known":
        sizes[r] = b
        hashes[r] = h
        facts[r] = (i,b,h,n)
assert len(feb) == 1134 and len(feb)+len(initial)+len(gap) == len(events)
c.close()

# Target only the revision IDs and parent IDs in the signed 41-day roster.
db = sqlite3.connect("file:shards/p325/index.sqlite?mode=ro&immutable=1", uri=True)
db.execute("PRAGMA query_only=ON")
info, parsed = {}, {}
blocks = defaultdict(list)
for v in sorted({v for i,r,t,p in events for v in (r,p) if v}):
    row = db.execute("""SELECT page,ts,parent,bytes,status,digest,block,offset
                        FROM revision WHERE rev=?""", (v,)).fetchone()
    if row is None:
        continue
    i,t,p,b,status,h,block,pos = row
    info[v] = (i,t,p,b,status,h)
    if status in ("ok","empty") and t < "2025-02-27":
        blocks[block].append((v,b,h,pos))
with open("shards/p325/body.zst", "rb") as body:
    for block, members in sorted(blocks.items()):
        offset,length,size,expected = db.execute(
            "SELECT addr,compressed,raw,sha256 FROM block WHERE id=?", (block,)).fetchone()
        body.seek(offset)
        raw = codec(body.read(length), size)
        assert hashlib.sha256(raw).hexdigest() == expected
        for v,b,h,pos in members:
            part = raw[pos:pos+b]
            assert len(part) == b and int(hashlib.sha1(part).hexdigest(),16) == int(h,36)
            txt = part.decode("utf8")
            tokens = scan(txt)
            n = None if tokens is None else sum(k == "ref" for k,*_ in tokens)
            n = n if n == refs(txt) == recount(txt) else None
            parsed[v] = (b,n)
            if v in facts:
                assert facts[v] == (info[v][0],b,h,n), ("verified fact changed", v)
db.close()

result = []
for i,r,t,p in events:
    status = None
    if r in feb:
        j,ts,parent,old,state = feb[r]
        assert (j,ts,parent) == (i,t,p)
        if state != "known":
            status = "child_" + state
        elif old != "known":
            status = "parent_" + old
        else:
            assert p in facts and r in facts and p in parsed and r in parsed
    if status is None:
        if r not in info:
            status = "missing_child"
        elif info[r][:4] != (i,str(t),p,sizes[r]) or (r in hashes and hashes[r] != info[r][5]):
            status = "child_mismatch"
        elif not p:
            status = "no_parent"
        elif p not in info:
            status = "missing_parent"
        elif info[p][0] != i:
            status = "other_page"
        elif info[p][1] >= str(t):
            status = "time_unconfirmed"
        elif p not in parsed or r not in parsed:
            status = "unreadable"
        else:
            status = "paired"
    before,refs0 = parsed[p] if status == "paired" else (None,None)
    after,refs1 = parsed[r] if status == "paired" else (None,None)
    result.append((i,r,t,p,status,before,after,refs0,refs1))
assert [row for row in result if str(row[2]) < "2025-01-31"] == initial
assert sum(row[4] == "paired" and row[1] in feb for row in result) == 1125
output = dict(columns="page_id rev ts parent status parent_bytes child_bytes parent_refs child_refs".split(),
              rows=result, checks=dict(opening_pairs_matched=len(initial), jan31_events=len(gap),
              february_events_matched=len(feb), blocks_verified=len(blocks), bodies_verified=len(parsed),
              signed_values_compared=len(set(facts).intersection(parsed)),
              known_both=sum(row[7] is not None and row[8] is not None for row in result)))
print(json.dumps(output,default=lambda t:t.isoformat(),separators=(",",":")))
