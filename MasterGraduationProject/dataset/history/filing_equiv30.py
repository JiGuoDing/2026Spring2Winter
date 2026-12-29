"""Pre-execution equivalence for the pinned February 2025 filing workload.

Instantiate FilingKeys once. keys(r, tool, bindings) accepts only context and the
already bound input of this particular call. Call only after ordinary access
and parent/argument validation. Never pass a trace row or the planned next step.
No positive candidate authorizes access. None means do not apply this rule.
"""
from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import lru_cache
from hashlib import file_digest,sha256
from pathlib import Path
import json
import re

from expanded.sec import OPENING, scoped_sql
from unified.sec import CONFIG, RESULTS, SCRIPTS, duckdb, reference

D = RESULTS.parent
PORTABLE = SCRIPTS/"portable_staging"
START = datetime(2025,2,1)
END = datetime(2025,3,1)
RULES = "eb655c1c9934c17f076b960885fbe0b5e4cc04190bb86449b63627a39bfc1f89"
ROSTERS = "aac38fe5789220078437e5e529fd84d282aba1e3a8378bdd6fb54c653967ac8a"
PROGRAMS = "e8047a321eb452c463c5b0e67114713c9d869d1174f83078cc2d80ee4f24fcc1"
MODES = ("literal","same_snapshot","verified","event")
ROLLING = "filings/publication_batches"
CHILDREN = {
    "chain/sql/finance_": ("balance_for_reports","citations_for_reports"),
    "scale/sql/finance_": ("liquidity_for_reports","capital_change_for_reports"),
    "continuation/finance/": ("capital_retention",),
    "continuity/sql/reports_": ("notice_items","questions_to_review","coverage_exceptions"),
    "affinity/sql/reports_": ("ranked_cover","share_alignment"),
}
PARENTS = {
    **{"filings/"+name:"filings/working_capital" for prefix,items in list(CHILDREN.items())[:3] for name in items},
    "filings/notice_items":ROLLING,
    "filings/questions_to_review":"filings/question_versions",
    "filings/coverage_exceptions":"filings/period_coverage",
    "filings/ranked_cover":"filings/ranked_evidence",
    "filings/share_alignment":"filings/current_share",
}


def need(ok, why):
    if not ok:
        raise ValueError(why)


def digest(path):
    with Path(path).open("rb") as f:
        return file_digest(f,"sha256").hexdigest()


def fp(value):
    return sha256(json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).digest()


def checked(name, expected):
    data = (RESULTS/name).read_bytes()
    need(sha256(data).hexdigest()==expected,"changed "+name)
    return json.loads(data)


def utc(at):
    need(type(at) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z",at),
         "UTC seconds required")
    return datetime.fromisoformat(at[:-1])


def window_position(times, now, days):
    """All visible notices are ordered by ready. Equality to the lower limit expires a notice."""
    return bisect_right(times,now-timedelta(days=days))


@dataclass(frozen=True)
class State:
    version: str
    original_stamp: str
    roster: str
    visible: tuple
    notices: tuple
    owners: frozenset
    periods: frozenset
    batches: frozenset


@dataclass(frozen=True)
class Prepared:
    keys: dict
    state: State
    # An intentionally unsafe comparator: same visible documents but no rolling expiry.
    # Never returned to users of keys().
    diagnostic_no_expiry: bytes


def _read_events(portable):
    for name in ("filing","amendment","fact","question_ref"):
        path = PORTABLE/(name+".parquet")
        need(digest(path)==portable["files"][path.name]["sha256"],"unverified "+name)
    with duckdb.connect(":memory:",config=CONFIG) as db:
        # No document values, reference answers, amendment_ready or future revisions on initial rows.
        reports = db.execute("SELECT accession,cik,period,ready FROM read_parquet(?)",
                             [str(PORTABLE/"filing.parquet")]).fetchall()
        corrections = db.execute("SELECT original,accession,ready FROM read_parquet(?)",
                                 [str(PORTABLE/"amendment.parquet")]).fetchall()
    return reports,corrections


class FilingKeys:
    """Only the immutable signed release is supported. No dynamic SQL or untracked corrections."""
    def __init__(self):
        report = checked("filing_business_v1.json",RULES)["report"]
        portable = checked("finance_portable_v1.json",report["inputs"]["portable_receipt"])
        roster = checked("live_sources/finance.json",ROSTERS)
        need(OPENING==START and roster["freeze"]==str(OPENING.isoformat())+"Z" and
             roster["source"]==portable["source_sha256"]==report["inputs"]["source"],"source mismatch")
        self.source = roster["source"]
        self.rosters = roster["groups"]
        self.rules = [(o,datetime.fromisoformat(a),datetime.fromisoformat(b))
                      for o,scope,a,b in report["rules"] if scope=="filings"]
        paths = {"filings/"+n:SCRIPTS/(n+".sql") for n in report["inputs"]["queries"]}
        paths.update({"filings/"+n:D/(prefix+n+".sql") for prefix,names in CHILDREN.items() for n in names})
        self.sql = {t:p.read_text(encoding="utf8") for t,p in paths.items()}
        self.scoped = {t:scoped_sql(q) for t,q in self.sql.items()}
        self.hashes = {t:[sha256(q.encode()).hexdigest(),sha256(self.scoped[t].encode()).hexdigest()]
                       for t,q in self.sql.items()}
        need(fp(self.hashes).hex()==PROGRAMS, "unreviewed SQL or scope transformation")
        self.parameters = {t:set(re.findall(r"\$([a-z_]+)",q)) for t,q in self.sql.items()}
        reports,corrections = _read_events(portable)
        events = [(t,"annual",a,cik,str(end)) for a,cik,end,t in reports]
        events.extend((t,"amendment",a,code,"") for a,code,t in corrections)
        self.events = tuple(sorted(events))
        self.times = tuple(e[0] for e in self.events)

    @lru_cache(maxsize=2048)
    def _state(self,group,limit):
        # The caller supplies only the number of events ready by this request.
        members = self.rosters[group]
        selected, changes = {},defaultdict(list)
        for t,kind,acc,who,period in self.events[:limit]:
            if kind == "annual":
                if group=="all" or who in members:
                    selected[acc] = (who,period,t)
            else:
                changes[acc].append((who,t))
        visible = tuple(sorted((a,t,tuple(sorted(v for _,v in changes[a])))
                               for a,(_,_,t) in selected.items()))
        roster = reference.signature([OPENING,group,members])
        # The receipt namespace uses the original database digest; it is verified
        # offline only. Candidate identity below uses visible IDs and event times.
        stamp = reference.signature([self.source,roster,visible])
        exposure = [(a,c,p,t.isoformat(),[(v,t2.isoformat()) for v,t2 in changes[a]])
                    for a,(c,p,t) in sorted(selected.items())]
        version = fp(["signed-finance-v1",roster,exposure]).hex()
        notices = sorted([(t,"annual") for _,_,t in selected.values()] +
                         [(ts,"amendment") for a in selected for _,ts in changes[a]])
        return State(version,stamp,roster,visible,tuple(t for t,_ in notices),
                     frozenset((c,a) for a,(c,_,_) in selected.items()),
                     frozenset((c,p) for c,p,_ in selected.values()),
                     frozenset((t.isoformat()+"Z",kind) for t,kind in notices))

    def active(self, owner, now):
        return [(a.isoformat(),b.isoformat()) for user,a,b in self.rules if owner==user and a<=now<b]

    def prepare(self,r,tool,bindings):
        if tool not in self.sql:
            return None
        now,owner,group = utc(r["at"]),r["tenant"],r["object"]
        need(r["scope"]=="filings" and r["mode"]=="filings" and group in self.rosters,"filing context")
        active = self.active(owner,now)
        if not active or not START<=now<END:
            return None
        need(type(bindings) is dict and bindings.keys()==self.parameters[tool]
             and bindings["tenant"]==owner and bindings["clock"]==r["at"],"bindings or tenant")
        bound = bindings.copy()
        del bound["clock"]
        for name in ("k","days"):
            if name in bound:
                maximum = (now-datetime.min).days if name=="days" else 2**31-1
                need(type(bound[name]) is int and 0<bound[name]<=maximum,"invalid "+name)
        if "report_day" in bound:
            need(str(date.fromisoformat(bound["report_day"]))==bound["report_day"],"report day")
        if "next_day" in bound:
            need(bound["report_day"]=="2023-12-31" and bound["next_day"]=="2024-12-31","year ends")
        state = self._state(group,bisect_right(self.times,now))
        for name in ("reports","pairs","batches","periods"):
            if name not in bound:
                continue
            keys = bound[name]
            need(type(keys) is list,"parent key list")
            if not keys:
                return None
            if name=="periods":
                allowed = {p for _,p in state.periods}
                need(all(p in allowed for p in keys),"invisible period")
            else:
                need(all(type(row) in (list,tuple) and all(type(cell) is str for cell in row) for row in keys),
                     "invalid parent key")
                if name=="pairs":
                    need(all(len(q)==4 and (q[0],q[1]) in state.periods and (q[0],q[2]) in state.periods
                             and q[3] in ("-1","0","1") for q in keys),"issuer-period pair")
                else:
                    allowed = state.owners if name=="reports" else state.batches
                    need(all(tuple(q) in allowed for q in keys),"invisible report or notice")
            need(len({fp(q) for q in keys})==len(keys),"duplicate parent key")
        sql_hash = self.hashes[tool][int(group!="all")]
        # Parent validation at the caller precedes key construction. No parent
        # amount enters the child identity unless that value is an actual SQL argument.
        invariant = fp([owner,active,group,tool,sql_hash,PARENTS.get(tool),bound,state.version])
        day = now.date().isoformat().encode()
        expiry = str(window_position(state.notices,now,bound["days"])).encode() if tool==ROLLING else b""
        keys = {"literal":sha256(invariant+r["at"].encode()).digest(),
                "same_snapshot":sha256(invariant+day).digest(),
                "verified":sha256(invariant+day+expiry).digest(),
                "event":sha256(invariant+expiry).digest()}
        return Prepared(keys,state,invariant)

    def keys(self,r,tool,bindings):
        p = self.prepare(r,tool,bindings)
        return p.keys if p is not None else None
