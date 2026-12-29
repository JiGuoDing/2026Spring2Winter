"""Exercise the three paths without another remote scan."""
import unittest
from unittest.mock import patch
from followup import workflows as w
from followup.decline import read


class Paths(unittest.TestCase):
    def test_changed_ranking_is_rejected(self):
        for tool in w.NEW:
            service = w.service(tool,{})
            detail = next(entry["tools"][tool]["rows"]
                          for entry in read(service.OUT/"measurements.json")["windows"]
                          if tool in entry["tools"])
            parent = [[r[1],r[2]] for r in (detail[::2] if tool==w.loss.CHANNEL else detail)]
            day = "2025-02-04" if tool==w.loss.CHANNEL else "2025-02-11"
            args = tool,service.SCOPE,dict(week_start="2025-01-20"),day+"T00:00:00Z","beta"
            receipt = dict(first=parent,second=detail,verified=True,sql_calls=2,detail_asof=day)
            with patch.object(service,"execute",return_value=receipt):
                self.assertEqual(w.execute(*args)["second"],detail)
                receipt["second"] = list(reversed(detail))
                with self.assertRaises(ValueError):
                    w.execute(*args)
                receipt["second"] = detail
                receipt["detail_asof"] = "2025-02-12"
                with self.assertRaises(ValueError):
                    w.execute(*args)

    def test_earlier_goals_preserved(self):
        for tool,path in w.prior.PATHS.items():
            self.assertEqual(w.PATHS[tool],path)
            self.assertIs(w.service(tool,{}),w.prior)

    def test_only_released_windows(self):
        from followup.catalog import describe
        for tool,path in w.NEW.items():
            spec = describe(tool,path)
            self.assertEqual(spec["bilingual_days"],25 if tool==w.loss.CHANNEL else 18)
            for week,example in spec["examples"].items():
                self.assertEqual(example["params"],dict(week_start=week))
                self.assertNotEqual(example["zh"],example["en"])


if __name__=="__main__":
    unittest.main()
