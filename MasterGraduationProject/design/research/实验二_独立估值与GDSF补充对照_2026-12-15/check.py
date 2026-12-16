"""Deterministic tests of the extra switches and priority queue, no stream writes."""
from run import Independent, u, POLICIES
from gdsf import GDSF, GDSFCover
from math import isclose
from types import SimpleNamespace


def make(cap, label="gdsf"):
    cls = GDSF if label == "gdsf" else Independent
    return cls(policy=POLICIES[label], budget_bytes=cap, cost=u.load_cost_profile(),
               chunk_byte_map={"a":10, "b":10, "c":10},
               fixed_pool_quotas={"plan":4,"rag":5,"resp":8,"act":3}, enable_shadow_audit=False)


def obj(key, size=5, chunks=()):
    ty = "rag" if chunks else "plan"
    return u.ByteCacheItem(uid=(ty,key), obj_type=ty, key=key, size_bytes=size,
                           rag_chunks=frozenset(chunks), snapshot="s")


def verify():
    c = make(10)
    a,b,d = [obj(k) for k in "abd"]
    c._gain = lambda item: {"a":10, "b":20, "d":15, "e":30, "f":15}[item.key]
    assert c.admit_or_replace(a,1) and c.admit_or_replace(b,2)
    c.record_access_hit(b.uid,3)
    assert c.freq[b.uid] == 2 and c.keys[b.uid][0] == 8
    # Candidate would evict a, then itself. No residents or clock may change.
    assert not c.admit_or_replace(obj("e",10),4)
    assert c.clock == 0 and c.total_bytes == 10 and set(c.items) == {a.uid,b.uid}
    assert c.admit_or_replace(d,5)
    assert c.clock == 2 and c.keys[d.uid][0] == 3 and a.uid not in c.freq
    c.record_access_hit(d.uid,6)
    assert c.keys[d.uid][0] == 8
    assert not c.admit_or_replace(obj("f"),7)
    assert c.admit_or_replace(obj("a",1),8) and c.freq[a.uid] == 1 and c.clock == 8
    assert b.uid not in c.freq
    GDSF.audit()
    for cls in (GDSF, GDSFCover):
        c = cls(policy=POLICIES["gdsf"], budget_bytes=100, cost=u.load_cost_profile(),
                chunk_byte_map={"a":10,"b":10,"c":10}, enable_shadow_audit=False)
        x,y,z = obj("x",1,"ab"),obj("y",1,"bc"),obj("z",2,"a")
        for it in (x,y,z):
            assert c.admit_or_replace(it,1)
        c.record_rag_chunk_hit(frozenset("ab"),"x",2)
        expected = [2,2,2] if cls is GDSF else [2,1,1]
        assert [c.freq[it.uid] for it in (x,y,z)] == expected
        c.record_rag_chunk_hit(frozenset("abc"),"other",3)
        expected = [3,3,3] if cls is GDSF else [3,2,1]
        assert [c.freq[it.uid] for it in (x,y,z)] == expected
        cls.audit()
    print("PASS: all providers vs exact or greedy cover")

    c = make(33)
    c._gain = lambda item: {"x":2,"y":4,"z":10}[item.key]
    x,y,z = obj("x",1,"ab"),obj("y",1,"bc"),obj("z",2,"ab")
    assert c.admit_or_replace(x,1) and c.admit_or_replace(y,2) and c.total_bytes == 32
    c.record_rag_chunk_hit(frozenset("ab"),"x",3)
    assert c.freq == {x.uid:2,y.uid:2}
    assert c.admit_or_replace(z,4) and c.total_bytes == 33 and x.uid not in c.items
    assert c.chunk_ref_count["b"] == 2
    c.on_update_event("u1","doc",{"a"},5)
    assert z.uid not in c.items and z.uid not in c.freq and c.total_bytes == 21
    GDSF.audit()
    for label in ("on","off","fixed"):
        c = make(20,label)
        q = SimpleNamespace(difficulty="join")
        c._inv_uid[a.uid].append(q)
        c.record_rate_request(a.uid,100)
        c.record_confirmed_invalidation("u1",a.uid,200)
        c.record_confirmed_invalidation("u1",a.uid,300)
        h,n = c._item_unit_time_value_H(a.uid,"plan",frozenset(),7300,is_present=False)
        assert n==1 and isclose(h, c._independent_gain("plan")/7200*(1 if label=="off" else 0.5))
        assert c.admit_or_replace(obj("plan"),7301) == (label!="fixed")
    print("PASS: rejection and rollback, clock, hit, tie, reset, shared blocks, invalidation, quota, on/off gains")


if __name__ == "__main__":
    verify()
