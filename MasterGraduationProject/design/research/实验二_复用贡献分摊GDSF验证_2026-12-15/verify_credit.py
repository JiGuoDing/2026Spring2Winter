"""Independent reference check for fractional credits using all resident bundles."""
from run import SharedCredit, EqualCredit, HERE, FORMAL, DatasetBundle, V4_LOCK, V12_DIR, u
import json
import math
import sys
from unittest.mock import patch


def verify(n):
    stream = f"v1_test_{n}"
    ds = DatasetBundle(V12_DIR)
    lock = json.loads((FORMAL/"v5_budget_lock.json").read_text(encoding="utf-8"))
    slo = json.loads(V4_LOCK.read_text(encoding="utf-8"))["d_slo_ms_by_profile"]["gemma-4-26b-a4b|gpu_100k"]
    for label,cls in [("share",SharedCredit),("equal",EqualCredit)]:
        class Reference(cls):
            def weights(self, chunks):
                actual = super().weights(chunks)
                groups = {b:[("rag",k) for k,bag in self.rag_bundles.items() if b in bag] for b in chunks}
                ids = set().union(*groups.values())
                assert ids == actual.keys()
                for uid,credit in actual.items():
                    ref = (math.fsum(1/len(pool) for pool in groups.values() if uid in pool)/len(chunks)
                           if label=="share" else 1/len(ids))
                    assert math.isclose(credit,ref,rel_tol=1e-12)
                return actual
        with patch.object(u,"UnifiedByteCache",Reference):
            replay = u.run_v5_byte_simulation(ds,stream_name=stream,policy="unified_lru_v5",
                    budget_lock=lock,d_slo_ms=slo,seed=42,enable_shadow_audit=False)
        old = json.loads((HERE/"data"/(stream+"_"+label+".json")).read_text(encoding="utf-8"))
        for k,v in replay.items():
            if k=="scheduler_mgmt":
                assert all(old[k][key]==val for key,val in v.items() if not key.endswith("_ms_total"))
            elif k!="policy":
                assert v==old[k], (stream,label,k)
        log = Reference.audit()
        assert all(old["gdsf_checks"][k]==v for k,v in log.items() if k!="hit_extra_ms")
        print("PASS", stream, label, log["rag_hits"], log["hits_rag"])


if __name__=="__main__":
    verify(int(sys.argv[1]))
