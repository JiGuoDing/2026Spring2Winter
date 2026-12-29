"""Explain both equivalent joins and verify every original edit-neighbor invocation.

No SQL or data on disk is replaced. This diagnostic never supplies costs to a cache.
"""
from hashlib import sha256
from pathlib import Path
from cachebench.dispatch import SOURCE, HERE as BASE, launch, plans, evidence, digest, data, check, pack
from cachebench.shadow import truth
from unified.remote import _send, _receive, _close
from unified.generate import save
from policies.calibrate import OUT

EDIT = "rolling/edit_neighbors"
TARGET = OUT/"join_check.json"

LOOP = '''
        from expanded.wiki import _instant,_bind
        from time import perf_counter_ns
        def explain(db,q,args):
            tree=json.loads(db.execute("EXPLAIN (FORMAT JSON) "+q,args).fetchone()[1])
            def walk(nodes):
                for node in nodes:
                    if "JOIN" in node["name"] or "LOOP" in node["name"]:
                        yield (node["name"],node["extra_info"])
                    yield from walk(node["children"])
            return list(walk(tree))
        require(wiki,"expected gpu04")
        for line in sys.stdin.buffer:
            cases=json.loads(line)["cases"]
            outputs=[]
            examples={}
            for r in cases:
                scope=r["object"]
                allowed,version=provider.state(r)
                require(allowed and r["steps"]==["rolling/edit_neighbors"],"scope")
                eng={"extension":backend.extra,"universe":backend.universe,"cohort":backend.cohort}.get(scope,backend.base)
                db=eng.db
                tool=r["steps"][0]
                original=eng.queries[tool]
                revised=original.replace("AND d-1 >=", "AND a.day_utc >=").replace("AND d+1 <", "AND b.day_utc <")
                require("AND a.day_utc >=" in revised and "AND b.day_utc <" in revised,"join change")
                when,args=_bind(tool,r["args"][0],_instant(r["at"]),r["tenant"],provider.rules)
                if eng is backend.base:
                    db.execute("SET schema='live'")
                    db.execute("SET VARIABLE cohort = ?",[scope])
                db.execute("SET VARIABLE as_of_time = ?",[when])
                if scope not in examples:
                    examples[scope]=dict(id=r["id"],original=explain(db,original,args),revised=explain(db,revised,args))
                start=perf_counter_ns()
                query=db.execute(revised,args)
                rows=query.fetchall()
                ns=perf_counter_ns()-start
                cols=[d[0] for d in query.description]
                outputs.append(dict(id=r["id"],snapshot="daily/"+scope+"/"+str(when.date()),scope=scope,
                    sql_ns=ns,n=len(rows),scope_sha256=eng.scope_hashes[scope],
                    result=sha256(pack([args,cols,rows])).hexdigest()))
            send(dict(cases=outputs,plans=examples,original=original,revised=revised))
'''


def program():
    node=(BASE/"node.py").read_text("utf8")
    return (BASE/"core.py").read_bytes()+b"\n"+(node[:node.index("        for line in sys.stdin.buffer:")]+LOOP+
             node[node.index("    finally:\n        backend.close()"):]).encode()


def inputs():
    cases={r["id"]:r for (h,day),rs in plans().items() if h=="gpu04" for r in rs if r["steps"]==[EDIT]}
    expected={}
    for t in truth():
        steps=[s for s in t["steps"] if s["tool"]==EDIT and s["sql_calls"]]
        if not steps:
            continue
        s,=steps
        uid=t["id"]
        check(s["verified"] and s["scope"]==cases[uid]["object"] and s["sql_ms"]>0,"reference")
        expected[uid]=dict(result=sha256(pack([s["bindings"],s["columns"],s["rows"]])).hexdigest(),
                           scope_sha256=s["scope_sha256"],snapshot=s["snapshot"],n=len(s["rows"]),
                           original_ms=s["sql_ms"],original_sha256=s["sql_sha256"])
    check(len(expected)==319,"unexpected number of executed neighbor lookups")
    return [cases[uid] for uid in expected],expected


def run():
    code=program()
    stamp=dict(inputs=evidence(),program=sha256(code).hexdigest(),code=digest(Path(__file__)))
    cases,expected=inputs()
    if TARGET.exists():
        b=data(TARGET)
        check(b["build"]==stamp,"signed report differs")
    else:
        proc,hello=launch("gpu04",data(SOURCE/"dual/environment.json")["gpu04"],code)
        try:
            print(hello,flush=True)
            _send(proc,dict(cases=cases))
            b=dict(_receive(proc,"gpu04"),hello=hello,build=stamp)
        finally:
            _close(proc)
    for row,r in zip(b["cases"],cases,strict=True):
        ref=expected[r["id"]]
        check(row["id"]==r["id"] and row["scope"]==r["object"] and row["sql_ns"]>0,"input")
        check(all(row[k]==ref[k] for k in ("result","n","snapshot","scope_sha256")),"changed result")
        check(sha256(b["original"].encode()).hexdigest()==ref["original_sha256"],"unfrozen SQL")
        row["original_ms"]=ref["original_ms"]
    save(TARGET,b)
    print(len(cases),sum(s["original_ms"] for s in b["cases"]),sum(s["sql_ns"] for s in b["cases"])/1e6)


if __name__=="__main__":
    run()
