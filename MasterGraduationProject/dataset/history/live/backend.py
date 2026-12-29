"""One dispatcher for the 57 existing Wikimedia tools. No result cache."""
from datetime import datetime
from pathlib import Path
from time import perf_counter_ns
from hashlib import sha256
from expanded import wiki
from expanded.wiki import _wire,_require,_instant,_digest,HISTORY,ENTRIES
from rolling_inputs.adapter import DailyPairs,TOOLS as PAIRS
from live import graph

OTHER={"extended/edited_missing","extended/unmatched_runs","extended/daily_coverage",
       "extended/byte_changes","extended/ref_per_size"}
ADDED="extension"

def profile(tool):
    if tool.startswith("filings/"): return "filings"
    if tool in graph.TOOLS or tool=="extended/ref_per_size": return "arrival"
    if tool in PAIRS or tool in OTHER: return "daily"
    mode=wiki.profile(tool)
    _require(mode!="opening","unhandled tool")
    return mode

class Backend:
    def __init__(self,root=None):
        from live import daily,roster
        self.closers=[]
        try:
            self.base=wiki.Backend(root)
            self.closers.append(self.base)
            self.db=self.base.db
            self.graph=graph.Graph(self.base)
            self.pairs=DailyPairs(self.base.root)
            self.closers.append(self.pairs)
            self.daily=daily.Backend(root=self.base.root)
            self.closers.append(self.daily)
            self.extra=roster.Backend()
            self.closers.append(self.extra)
            self.groups={**self.base.groups, ADDED:self.extra.groups[ADDED]}
            _require(len(self.groups[ADDED])==50000 and not self.groups["all"].intersection(self.groups[ADDED]),
                     "new and opening groups overlap")
            self.scope_hashes={g:_digest(sorted(ids)) for g,ids in self.groups.items()}
            self.sql_hashes=self.base.sql_hashes
            self.source_hashes=dict(self.base.source_hashes)
            for component in (self.daily,self.extra):
                for k,h in component.source_hashes.items():
                    _require(self.source_hashes.get(k,h)==h,"source mismatch "+k)
                    self.source_hashes[k]=h
            self.source_hashes["results/live_sources/tokens.json.gz"]=graph.SHA
            self.source_hashes["results/rolling_inputs_jan31/pairs.json"]=self.pairs.sha
            self.source_hashes["executed_size_sql"]=sha256(daily.runtime_query("extended/ref_per_size").encode()).hexdigest()
            _require(set(self.daily.sql_hashes)==OTHER and len(graph.TOOLS)==17 and len(PAIRS)==10,"SQL coverage")
        except BaseException:
            self.close()
            raise

    def execute(self,tool,params,at,tenant,scope="all"):
        now=_instant(at)
        if not any(owner==tenant and domain=="wiki" and datetime.fromisoformat(lo)<=now<datetime.fromisoformat(hi)
                   for owner,domain,lo,hi in self.base.rules):
            return self.base.execute(tool,params,at,tenant,scope)
        _require(scope in self.groups and tool in ENTRIES,"unknown tool or object")
        if scope==ADDED:
            _require(wiki.profile(tool)=="daily","missing evidence for extension")
            r=self.extra.execute(tool,params,at,tenant,scope)
        elif tool in graph.TOOLS:
            r=self.graph.execute(tool,params,at,tenant,scope)
        elif tool in OTHER:
            r=self.daily.execute(tool,params,at,tenant,scope)
        elif tool in PAIRS:
            midnight=datetime.combine(now.date(),datetime.min.time())
            args=graph.arguments(tool,params,midnight,tenant,self.base.rules)
            start=perf_counter_ns()
            rows=self.pairs.execute(tool,params,at,tenant,scope)
            ms=(perf_counter_ns()-start)/1e6
            r=dict(sql_sha256=self.sql_hashes[tool],sql_calls=1,sql_ms=None,elapsed_with_reference_ms=ms,
                   status="ok" if rows else "empty",columns=[x["name"] for x in ENTRIES[tool]["outputs"]],
                   rows=rows,verified=True,verification="revision_pair_reference",bindings=args,
                   null_cells=sum(v is None for row in rows for v in row),reference_sha256=_digest(rows),
                   scope=scope,scope_sha256=self.scope_hashes[scope],scope_size=len(self.groups[scope]),
                   as_of=_wire(midnight),snapshot=f"wiki-pairs/{now.date()}")
        else:
            r=self.base.execute(tool,params,at,tenant,scope)
        _require(r["verified"] and r["scope_sha256"]==self.scope_hashes[scope],"bad scope or verification "+tool)
        # A uniform domain clock for composing different tools. Retain backend
        # snapshot provenance for independent auditing.
        r["input_snapshot"]=r["snapshot"]
        if profile(tool)=="daily":
            r["snapshot"]=f"daily/{scope}/{now.date()}"
        else:
            from bisect import bisect_right
            r["snapshot"]=f"arrival/{scope}/{now.date()}/{bisect_right(self.base.change_times,now)}"
        return r

    def close(self):
        for item in reversed(self.closers): item.close()
        self.closers=[]
