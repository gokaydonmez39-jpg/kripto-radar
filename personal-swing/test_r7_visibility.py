"""Focused offline visibility tests; no provider IO, historical fixture unchanged."""
from datetime import timedelta
from unittest.mock import patch
import unittest
from contextlib import nullcontext
import r7_automatic_writer as a

D=a.DEADLINE
US=timedelta(microseconds=1)
ROW={'verdict':'EXACT_ACTUAL_R6_CALL_SYNTHETIC_RECEIPT','operation_key':a.KEY,'source_kind':'SYNTHETIC_ACTUAL_R6_CALL','source_commit':a.COMMIT,'fixture_run_id':999001,'source_asof':'2026-10-27','body_sha':a.BODY,'envelope_sha':a.ENV,'version':1,'accepted_at':D-timedelta(seconds=1),'production_authority':False,'google_write_authority':False}
PENDING={**ROW,'verdict':'HOLD_EFFECT','version':0,'accepted_at':None}

class Fake:
    def __init__(self, sequence):
        self.sequence=iter(sequence);self.attempts=0;self.observations=0
    def observe(self):
        self.observations+=1;return next(self.sequence)
    def apply_once(self,raw):
        self.attempts+=1;raise TimeoutError('synthetic only')

class Connection:
    def __init__(self,clock):self.clock=clock;self.calls=[]
    def transaction(self):return nullcontext()
    def execute(self,sql,params=None):
        self.calls.append(sql)
        if 'observe_actual_r6_panel' in sql:return Result([ROW])
        if sql=='SELECT clock_timestamp() AS observed_at':return Result(self.clock)
        return Result([])
class Result:
    def __init__(self,rows):self.rows=rows
    def fetchall(self):return self.rows

class VisibilityCases:
    def simulate(self, observations, *, apply=True, expected=None, error=None, attempts=1):
        p=Fake(observations)
        with patch.object(a,'capture',return_value='synthetic-stage-only'):
            if error:
                with self.assertRaisesRegex(a.Hold,error):a.run(p,allow_apply=apply)
            else:
                got=a.run(p,allow_apply=apply)
                self.assertEqual(got['timely_visibility_proven'],expected)
                self.assertFalse(got['production_authority']);self.assertEqual(got['full_final'],'HOLD')
        self.assertEqual(p.attempts,attempts)
        self.assertEqual(p.observations,len(observations))
    def test_visibility_one_microsecond_before(self):
        self.simulate([(D-timedelta(seconds=2),PENDING),(D-US,ROW)],expected=True)
    def test_visibility_exact_deadline(self):
        self.simulate([(D-timedelta(seconds=2),PENDING),(D,ROW)],error='TIMELY_COMMIT_VISIBILITY_UNPROVEN_NO_RETRY')
    def test_visibility_one_microsecond_after(self):
        self.simulate([(D-timedelta(seconds=2),PENDING),(D+US,ROW)],error='TIMELY_COMMIT_VISIBILITY_UNPROVEN_NO_RETRY')
    def test_visibility_historical_late_read_only(self):
        self.simulate([(D+US,ROW)],expected=False,attempts=0)
    def test_visibility_historical_timely_read_only(self):
        self.simulate([(D-US,ROW)],expected=True,attempts=0)
    def test_visibility_receipt_after_observation(self):
        self.simulate([(D-timedelta(seconds=2),PENDING),(D-timedelta(seconds=1, microseconds=1),ROW)],error='RECEIPT_AFTER_OBSERVATION')
    def test_visibility_cross_transaction_clock_regression(self):
        first=D-timedelta(milliseconds=500)
        self.simulate([(first,PENDING),(first-US,ROW)],error='OBSERVATION_CLOCK_REGRESSION')
    def test_visibility_no_commit_no_second_apply(self):
        self.simulate([(D-timedelta(seconds=2),PENDING),(D-US,PENDING)],error='COMMIT_UNCONFIRMED_NO_RETRY')
    def test_visibility_initial_pending_at_deadline(self):
        self.simulate([(D,PENDING)],error='PENDING_NOT_AUTHORIZED_OR_EXPIRED',attempts=0)
    def observe_fixture(self,clock,expected=None,error=None):
        c=Connection(clock);p=a.Provider(lambda:nullcontext(c))
        with patch.object(p,'_identity',return_value=D-timedelta(seconds=2)):
            if error:
                with self.assertRaisesRegex(a.Hold,error):p.observe()
            else:
                now,row=p.observe();self.assertEqual(now,expected);self.assertEqual(row,ROW)
        self.assertEqual(c.calls,['SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY','SELECT * FROM r7_fixture.observe_actual_r6_panel(%s,%s)','SELECT clock_timestamp() AS observed_at'])
    def test_provider_samples_clock_after_receipt(self):
        self.observe_fixture([{'observed_at':D-US}],expected=D-US)
    def test_provider_rejects_clock_regression(self):
        self.observe_fixture([{'observed_at':D-timedelta(seconds=3)}],error='OBSERVATION_CLOCK_REGRESSION')
    def test_provider_rejects_missing_clock_row(self):
        self.observe_fixture([],error='OBSERVATION_CLOCK_CARDINALITY')
    def test_provider_rejects_naive_clock(self):
        self.observe_fixture([{'observed_at':D.replace(tzinfo=None)}],error='CLOCK')

class Tests(VisibilityCases,unittest.TestCase):pass
if __name__=='__main__':unittest.main()
