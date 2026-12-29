"""Read-only gpu04 probe, composed with the pinned lexer and decoder by token_build.py."""
from collections import defaultdict
import gzip
import json
import os
from pathlib import Path
import pwd
import socket
import sqlite3
import sys


def digest(values):
    payload = json.dumps(sorted(set(values)), ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf8")).hexdigest()


assert __debug__ and socket.gethostname() == "gpu04" and pwd.getpwuid(os.getuid()).pw_name == "jgd"
assert str(Path.cwd()) == ROOT and os.nice(0) >= 15 and os.getloadavg()[0] < len(os.sched_getaffinity(0))
for name, expected in FILES.items():
    path = Path(name)
    assert path.absolute() == path.resolve() and path.stat().st_uid == os.getuid()
    with path.open("rb") as stream:
        assert hashlib.file_digest(stream, "sha256").hexdigest() == expected, name

fixtures()
db = sqlite3.connect("file:shards/p325/index.sqlite?mode=ro&immutable=1", uri=True)
db.execute("PRAGMA query_only=ON")
blocks = defaultdict(list)
for page, rev, ts, parent, state, size, num, sha1, categories, links in LEDGER:
    row = db.execute("""SELECT page,ts,parent,bytes,digest,status,kind,block,offset
                        FROM revision WHERE rev=?""", (rev,)).fetchone()
    if not row:
        assert state == "not_in_shard"
        continue
    if row[5] != "ok":
        assert state == "xml_" + row[5]
        continue
    assert row[:3] == (page, ts.replace("T"," "), parent)
    if row[6] != "no_directive":
        assert state == "redirect_or_uncertain"
        continue
    assert state == "known" and row[3:5] == (size,sha1)
    blocks[row[7]].append((rev,page,row[8],size,sha1,num,categories,links))

result = []
verified = set()
with open("shards/p325/body.zst", "rb") as body:
    for block, entries in sorted(blocks.items()):
        addr, length, size, h = db.execute(
            "SELECT addr,compressed,raw,sha256 FROM block WHERE id=?", (block,)).fetchone()
        body.seek(addr)
        raw = codec(body.read(length), size)
        assert hashlib.sha256(raw).hexdigest() == h, block
        for rev, page, pos, nbytes, sha1, refs_expected, cat_sha, link_sha in entries:
            data = raw[pos:pos+nbytes]
            assert len(data) == nbytes and int(hashlib.sha1(data).hexdigest(),16) == int(sha1,36)
            text = data.decode("utf8")
            found = scan(text)
            assert found is not None and rev not in verified
            assert sum(k == "ref" for k,*_ in found) == refs_expected == refs(text) == recount(text)
            assert digest(t for k,t,*_ in found if k == "category") == cat_sha
            assert digest(t for k,t,*_ in found if k == "link") == link_sha
            for kind,target,start,end in found:
                assert 0 <= start < end <= len(text)
                literal = text[start:end]
                if kind == "ref":
                    assert not target and literal[:4].lower() == "<ref" and literal.endswith(">")
                else:
                    assert kind in ("category", "link") and target
                    assert literal.startswith("[[") and literal.endswith("]]")
                result.append((page, rev, kind, target, start, end))
            verified.add(rev)
db.close()
assert verified == {row[1] for row in LEDGER if row[4] == "known"}
result.sort(key=lambda row: (row[0], row[1], row[4], row[2], row[5], row[3]))
audit = dict(blocks_verified=len(blocks), bodies_verified=len(verified), rows=result)
sys.stdout.buffer.write(gzip.compress(json.dumps(audit,ensure_ascii=False,separators=(",",":")).encode(),
                                      compresslevel=4,mtime=0))
