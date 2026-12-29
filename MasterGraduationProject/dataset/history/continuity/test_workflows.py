import unittest
from continuity.workflows import execute,prepare,PATHS

class Walkthrough(unittest.TestCase):
    def test_from_only_business_inputs(self):
        examples={
            "pages_leader_review":{"width_days":7,"k":10,"min_days":2},
            "pages_cluster_neighbors":{"width_days":7,"k":20},
            "filings/notice_items":{"days":7},
            "filings/questions_to_review":{},
            "filings/coverage_exceptions":{}
        }
        self.assertEqual(set(PATHS),set(examples))
        for tool,params in examples.items():
            with self.subTest(child=tool):
                result=execute(tool,"all",params,"2025-02-28T18:00:00Z","alpha")
                self.assertEqual(result["sql_calls"],2)
                self.assertTrue(result["first"] and result["second"])
                self.assertEqual(set(result["text"]),{"zh","en"})

    def test_access_and_input_rejection(self):
        with self.assertRaises(PermissionError):
            prepare("filings/questions_to_review","all",{},"2025-02-22T00:00:00Z","beta")
        with self.assertRaises(ValueError):
            prepare("filings/questions_to_review","all",{"reports":[]},"2025-02-01T00:00:00Z","alpha")

if __name__=="__main__": unittest.main()
