"""Tests for the two new entry points and the previous routing boundary."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch
from continuation import workflows as w

PAGES = w.wiki.TOOL, "bot", {"width_days":3,"k":20}, "2025-02-02T08:10:14Z", "beta"
REPORTS = w.finance.TOOL, "early_release", {"report_day":"2023-12-31","k":5}, "2025-02-24T19:35:08Z", "alpha"


class TestRoutes(TestCase):
    def test_inherited_paths_delegate(self):
        self.assertEqual(len(w.PATHS),37)
        self.assertEqual(sum(len(path)==2 for path in w.PATHS.values()),32)
        self.assertEqual(w.prior.PATHS.keys(),w.PATHS.keys()-w.NEW.keys())
        for goal,path in w.prior.PATHS.items():
            self.assertEqual(path,w.PATHS[goal])
            for method in ("prepare","request","execute"):
                args = (goal,*PAGES[1:]) + (("zh",) if method=="request" else ())
                with patch.object(w.prior,method) as invoke:
                    self.assertIs(getattr(w,method)(*args),invoke.return_value)
                    invoke.assert_called_once_with(*args)

    def test_languages_and_isolation(self):
        for args in (PAGES,REPORTS):
            zh,en = (w.request(*args,lang) for lang in ("zh","en"))
            self.assertEqual(zh[1],en[1])
            self.assertEqual(zh[1]["steps"],list(w.NEW[args[0]]))
            self.assertEqual(set(zh[0]),{"at","tenant","text","language"})
            self.assertNotEqual(zh[0]["text"],en[0]["text"])
            self.assertIsNot(args[2],zh[1]["params"])
            with self.assertRaises(ValueError):w.request(*args,"fr")
            with self.assertRaises(ValueError):w.prepare(*args[:2],dict(args[2],page_ids=[]),*args[3:])

    def test_auth_before_executing(self):
        for args,module,tenant in ((PAGES,w.wiki,"gamma"),(REPORTS,w.finance,"beta")):
            with patch.object(module,"run") as invoke:
                with self.assertRaises(PermissionError):w.execute(*args[:4],tenant)
                invoke.assert_not_called()
        with self.assertRaises(ValueError):
            w.prepare(*PAGES[:3],"2025-02-01T23:59:59Z","alpha")

    def test_live_wiki_route(self):
        receipts = w.wiki.run(*PAGES[1:])
        with patch.object(w.wiki,"run",return_value=receipts):
            output = w.execute(*PAGES)
            self.assertEqual(output["step_snapshots"],["daily/bot/2025-02-01","daily/bot/2025-02-02"])
            self.assertEqual(output["second"][0][:3],[1,57342723,17])
            self.assertEqual(output["sql_calls"],2)
            receipts[1]["source_snapshot"]=receipts[1]["snapshot"]
            with self.assertRaises(ValueError):w.execute(*PAGES)

    def test_live_finance_and_changed_inputs(self):
        receipts = w.finance.run(*REPORTS[1:])
        with patch.object(w.finance,"run",return_value=receipts):
            output = w.execute(*REPORTS)
            self.assertEqual(output["second"][3][5],6)
            self.assertEqual(output["step_snapshots"],[output["snapshot"]]*2)
            self.assertEqual(output["status"],"verified")
            original = deepcopy(receipts[1])
            for mutate in ("order","snapshot","scope"):
                receipts[1]=deepcopy(original)
                if mutate=="order":receipts[1]["rows"].reverse()
                if mutate=="snapshot":receipts[1]["snapshot"]+="!"
                if mutate=="scope":receipts[1]["portfolio"]="all"
                with self.assertRaises(ValueError):w.execute(*REPORTS)

    def test_empty_rank_never_triggers_child(self):
        out = w.execute(REPORTS[0],"off_cycle",*REPORTS[2:])
        self.assertEqual((out["status"],out["sql_calls"],out["second"]),("empty_parent_skipped",1,[]))
