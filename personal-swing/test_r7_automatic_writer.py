import copy, unittest
from datetime import timedelta
from unittest.mock import patch
import r7_automatic_writer as a

row={'verdict':'EXACT_ACTUAL_R6_CALL_SYNTHETIC_RECEIPT','operation_key':a.KEY,'source_kind':'SYNTHETIC_ACTUAL_R6_CALL','source_commit':a.COMMIT,'fixture_run_id':999001,'source_asof':'2026-10-27','body_sha':a.BODY,'envelope_sha':a.ENV,'version':1,'accepted_at':a.DEADLINE-timedelta(seconds=1),'production_authority':False,'google_write_authority':False}
pending={**row,'verdict':'HOLD_EFFECT','version':0,'accepted_at':None}
class Fake:
    def __init__(self,rows,fail=False): self.rows=iter(rows);self.attempts=0;self.fail=fail
    def observe(self): return next(self.rows)
    def apply_once(self,raw):
        self.attempts+=1
        if self.fail: raise TimeoutError()
class Tests(unittest.TestCase):
    def test_actual_planner_committed(self):
        p=Fake([(a.DEADLINE+timedelta(seconds=1),row)])
        self.assertEqual(a.run(p)['status'],'ALREADY_COMMITTED_READBACK_ONLY');self.assertEqual(p.attempts,0)
    def test_pending_expired(self):
        p=Fake([(a.DEADLINE,pending)])
        with self.assertRaises(a.Hold): a.run(p,allow_apply=True)
        self.assertEqual(p.attempts,0)
    def test_pending_unapproved(self):
        p=Fake([(a.DEADLINE-timedelta(seconds=1),pending)])
        with self.assertRaises(a.Hold): a.run(p)
        self.assertEqual(p.attempts,0)
    def test_lost_response_reconciles_once(self):
        p=Fake([(a.DEADLINE-timedelta(seconds=2),pending),(a.DEADLINE,row)],fail=True)
        self.assertEqual(a.run(p,allow_apply=True)['status'],'EXACT_SYNTHETIC_COMMIT_READBACK');self.assertEqual(p.attempts,1)
    def test_lost_response_without_commit_holds(self):
        p=Fake([(a.DEADLINE-timedelta(seconds=2),pending),(a.DEADLINE,pending)],fail=True)
        with self.assertRaises(a.Hold): a.run(p,allow_apply=True)
        self.assertEqual(p.attempts,1)
    def test_wrong_body_holds(self):
        p=Fake([(a.DEADLINE,{**row,'body_sha':'0'*64})])
        with self.assertRaises(a.Hold): a.run(p)
        self.assertEqual(p.attempts,0)
if __name__=='__main__': unittest.main()
