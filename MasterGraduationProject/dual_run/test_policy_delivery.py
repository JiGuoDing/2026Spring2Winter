from pathlib import Path
import json
import tempfile
from unittest import TestCase
from zipfile import ZipFile
from .invoice_extension import validate
from .invoice_pilot import summarize
from .policy_pack import inspect
from .policy_report import answer_flags
from .policy_run import schedule


class AuditChecks(TestCase):
    def test_probes_are_excluded_from_medians_but_errors_disqualify(self):
        points=[dict(key='16',database='x',stage='measure' if i>=3 else 'warm',
                     database_ms=i+4997,service_ms=i+5000,client_ms=i+5020,error=False)for i in range(23)]
        result=summarize(points)['16']
        self.assertEqual(5009.5,result['database_ms']['median'])
        self.assertEqual(5018,result['database_ms']['p95'])
        self.assertTrue(result['eligible'])
        points[0]['error']='timeout'
        self.assertFalse(summarize(points)['16']['eligible'])

    def test_extension_is_bounded(self):
        record={k:dict(queries=20,errors=0,database_ms=dict(median=4500))for k in ['16','24','32','40','normal']}
        validate(record)
        record['40']['database_ms']['median']=5000
        with self.assertRaises(AssertionError):
            validate(record)
        record['40']['database_ms']['median']=4900
        record['24']['errors']=1
        with self.assertRaises(AssertionError):
            validate(record)

    def test_no_formal_and_no_hidden_extra_case(self):
        counts=[]
        for profile in ('normal','heavy'):
            for mode in ('controlled','autonomous'):
                cases=schedule(Path(profile),mode)
                counts.append(sum(len(c['order'])for c in cases))
                with self.assertRaises(AssertionError):
                    schedule(Path(profile),mode,True)
        self.assertEqual([4,24,4,4],counts)

    def test_currency_is_only_screened_against_special_review(self):
        facts=dict(question='专项审计全币种',sql=[dict(step_id='sql_contracts_pending',rows=[[3,103.6]])])
        packet=dict(answer='总账 350.8 CNY，合同 103.6 原值',unit_flags=[],unmatched_values=[])
        self.assertFalse(answer_flags(facts,packet))
        packet['answer']='合同 103.6 CNY，逐笔核对'
        self.assertEqual(['currency_label','check_linkage_claim'],answer_flags(facts,packet))

    def test_corrupt_archive_rejected(self):
        with tempfile.TemporaryDirectory()as d:
            path=Path(d)/'corrupt.zip'
            with ZipFile(path,'x')as z:
                z.writestr('record',b'test')
                z.writestr('evidence.sha256','0'*64+'  record\n')
            with self.assertRaises(ValueError):
                inspect(path)
