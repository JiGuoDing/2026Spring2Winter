"""Bind the existing offline checker to the equivalent SQL and its own calibration."""
from unittest.mock import patch
from policies import shadow, efficient
from policies.plan_check import EDIT, TARGET
from cachebench.dispatch import data, check
from cachebench.shadow import by_day


def joined_days():
    revised = {row["id"]:row for row in data(TARGET)["cases"]}
    for host, day, rows, ref in by_day():
        for uid,t in ref.items():
            for s in t["steps"]:
                if s["tool"] == EDIT and s["sql_calls"]:
                    item = revised.pop(uid)
                    check(item["original_ms"]==s["sql_ms"], "query mismatch")
                    s["sql_ms"] = item["sql_ns"]/1e6
        yield host,day,rows,ref
    check(not revised, "unused cases")


if __name__ == "__main__":
    with patch.multiple(shadow, evidence=efficient.evidence, build=efficient.build, CAL=efficient.CAL,
                        SHADOW=efficient.OUT/"shadow.json", by_day=joined_days):
        shadow.verify()
