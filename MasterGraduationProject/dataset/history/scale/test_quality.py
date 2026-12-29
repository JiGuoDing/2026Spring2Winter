import unittest
from scale.quality import measure
from scale.generate import BRANCHES

RANK="growth_top"

def row(i, *, name=RANK, user="user-a", when=1, tenant="alpha", version=2,
        status="ok", action="independent", value="same-output", scope="people"):
    at=f"2025-02-02T10:00:{when:02d}Z"
    r=dict(id=str(i),user=user,tenant=tenant,scope="wiki",intent=name,object=scope,at=at,action=action,
           wave=1,params={"k":5})
    steps=[dict(n=5,tool=tool,sql_calls=1,key=(tenant,tool,scope,version),result=value)
           for tool in BRANCHES.get(name,[name])]
    return r,dict(id=str(i),at=at,status=status,steps=steps)

class Precedents(unittest.TestCase):
    def test_matches_strictly_earlier_different_user_same_scope_version(self):
        after=row(2,name="growth_edits",user="user-b",when=2)
        for changes in (dict(user="user-b"),dict(tenant="beta"),dict(when=2),dict(version=3),
                        dict(action="periodic"),dict(action="resend"),dict(action="follow_current"),
                        dict(status="empty"),dict(scope="villages")):
            with self.subTest(changes):
                p,e=measure([row(1,**changes),after],True)
                self.assertEqual(e,[])
                self.assertEqual(p["panels"]["chain"]["other_intent_rank"],0)
        p,e=measure([row(1),after],True)
        self.assertEqual(e[0]["steps"][0]["age_seconds"],1)
        self.assertEqual(p["panels"]["chain"]["other_intent_rank_no_whole"],1)

    def test_whole_match_and_different_intent_can_coexist(self):
        p,e=measure([row(1,name="growth_edits"),row(2,user="user-c",when=2),
                     row(3,name="growth_edits",user="user-b",when=3)],True)
        self.assertEqual(e[-1]["whole"],"1")
        self.assertEqual(e[-1]["steps"][0]["prior"],"2")
        self.assertEqual(p["panels"]["chain"]["other_intent_rank"],1)
        self.assertEqual(p["panels"]["chain"]["other_intent_rank_no_whole"],0)

    def test_identical_signature_different_output_fails(self):
        with self.assertRaises((ValueError,AssertionError,RuntimeError)):
            measure([row(1),row(2,when=3,value="different-output")])

    def test_count_one_target_not_pairs(self):
        p,e=measure([row(1),row(2,name="growth_edits",when=2),
                     row(3,user="user-b",name="growth_streak_detail",when=3)],True)
        self.assertEqual(len(e),1)
        self.assertEqual(e[-1]["steps"][0]["prior"],"2")
        self.assertEqual(p["panels"]["chain"]["from_another_chain"],1)
        self.assertEqual(p["panels"]["chain"]["other_intent_rank_no_whole"],1)

if __name__=="__main__":
    unittest.main()
