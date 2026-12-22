"""Observe only successful answer writes on the validation flow."""
from .common import *
from unittest.mock import patch
from sim.c4_queue_and_runner import OfflineEvaluator
def main():
    dest=D/'driver'
    dest.mkdir()
    orig=OfflineEvaluator.on_store_entry
    writes=[]
    def save(self,entry,r_raw,raw_ts_s,diff):
        writes.append(dict(req=entry.req_id,arrival=raw_ts_s,written=entry.last_access_ts_s,
                      docs='|'.join(sorted(entry.doc_ids)),seq=entry.store_seq))
        return orig(self,entry,r_raw,raw_ts_s,diff)
    with patch.object(OfflineEvaluator,'on_store_entry',save):
        replay((dest,DRIVER))
    table(dest/'writes.csv',writes)
    b=bundle(S)
    ws=b.effective_working_set_ref(None)
    cfg=read((dest/stem(DRIVER)).with_suffix('.json'))['config']
    info=dict(slots=round(ws['resp']*cfg['capacity_tier']),threshold=cfg['sim_threshold'])
    dump(dest/'parameters.json',info)
    print(info,len(writes))
if __name__=='__main__':main()
