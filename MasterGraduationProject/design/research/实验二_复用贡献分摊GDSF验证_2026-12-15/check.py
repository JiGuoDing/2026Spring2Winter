"""Small deterministic tests. Does not generate any output files."""
from math import isclose, fsum
from run import SharedCredit, EqualCredit, u


def make(cls):
    c = cls(policy="unified_lru_v5", budget_bytes=1000, cost=u.load_cost_profile(),
            chunk_byte_map=dict.fromkeys("1234", 10), enable_shadow_audit=False)
    for key, chunks in zip("ABC", ("12", "23", "24")):
        x = u.ByteCacheItem(uid=("rag", key), obj_type="rag", key=key,
                            size_bytes=2, rag_chunks=frozenset(chunks), snapshot="s")
        assert c.admit_or_replace(x,1)
    assert c.total_bytes == 46
    return c


def test():
    q = frozenset("123")
    for cls,expected in ((SharedCredit,(4/9,4/9,1/9)),(EqualCredit,(1/3,1/3,1/3))):
        c = make(cls)
        before = dict(c.freq)
        c.record_rag_chunk_hit(q,"other",2)
        for k,w in zip("ABC",expected):
            uid = ("rag",k)
            assert isclose(c.freq[uid]-before[uid],w)
            assert isclose(c.keys[uid][0], (1+w)*c._independent_gain("rag")/22)
        assert isclose(fsum(c.freq.values()),4)
        c.on_update_event("remove C","doc",{"4"},3)
        assert c.chunk_ref_count["2"]==2 and ("rag","C") not in c.freq
        assert c.weights(q) == {("rag","A"):0.5,("rag","B"):0.5}
        c.record_rag_chunk_hit(q,"other",4)
        assert c.weights(frozenset("1")) == {("rag","A"):1}
        assert not c.has_rag_complete(frozenset("14"))
        c.on_update_event("remove B","doc",{"3"},5)
        c.record_rag_chunk_hit(frozenset("12"),"A",6)
        assert isclose(c.freq[("rag","A")],1+expected[0]+0.5+1)
        p = u.ByteCacheItem(uid=("plan","P"),obj_type="plan",key="P",size_bytes=2,snapshot="s")
        assert c.admit_or_replace(p,7)
        c.record_access_hit(p.uid,8)
        assert c.freq[p.uid] == 2
        checks = cls.audit()
        assert checks["rag_credit"] == checks["rag_hits"] == 3
    print("PASS weights 4/9,4/9,1/9, equal split, shared storage, removal, one provider, non-RAG hit, priorities")


if __name__ == "__main__":
    test()
