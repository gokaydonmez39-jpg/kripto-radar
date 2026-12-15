import copy, unittest
from datetime import timedelta
from unittest.mock import patch
import r7_automatic_writer as a
import r7_panel_stage as stage
import runner
from test_r7_visibility import VisibilityCases

# Historical public synthetic fixture only: analysis_fingerprint of
# a237de14ac05a0afbe66e34e05ba3d45a2603001, not current production authority.
# This value reconstructs the existing BODY/ENV exactly; never re-seal a receipt.
HISTORICAL_POLICY_SHA = "df438deefba671da0c116a8c5fa62c258bde76e00c2a04c41694b2ceea1e0415"

row={'verdict':'EXACT_ACTUAL_R6_CALL_SYNTHETIC_RECEIPT','operation_key':a.KEY,'source_kind':'SYNTHETIC_ACTUAL_R6_CALL','source_commit':a.COMMIT,'fixture_run_id':999001,'source_asof':'2026-10-27','body_sha':a.BODY,'envelope_sha':a.ENV,'version':1,'accepted_at':a.DEADLINE-timedelta(seconds=1),'production_authority':False,'google_write_authority':False}
pending={**row,'verdict':'HOLD_EFFECT','version':0,'accepted_at':None}
class Fake:
    def __init__(self,rows,fail=False): self.rows=iter(rows);self.attempts=0;self.fail=fail
    def observe(self): return next(self.rows)
    def apply_once(self,raw):
        self.attempts+=1
        if self.fail: raise TimeoutError()
class Tests(VisibilityCases, unittest.TestCase):
    def historical_run(self, provider, **kwargs):
        # Keep the historical test isolated; runtime capture() must continue
        # rejecting current/unknown policy drift before any provider access.
        with patch.object(runner, 'analysis_fingerprint', return_value=HISTORICAL_POLICY_SHA):
            return a.run(provider, **kwargs)

    def test_historical_capture_exact_existing_seal(self):
        with patch.object(runner, 'analysis_fingerprint', return_value=HISTORICAL_POLICY_SHA):
            captured=stage.capture_actual_call()
            self.assertEqual(captured['envelope']['body_sha'],a.BODY)
            self.assertEqual(captured['envelope_sha'],a.ENV)
            self.assertEqual(captured['capture_count'],1)
            self.assertEqual(captured['google_posts'],0)
            self.assertEqual(stage.sha(a.capture()),a.ENV)

    def test_current_policy_drift_holds_before_provider_io(self):
        # A current-code capture is not the sealed historical operation.
        actual=runner.analysis_fingerprint()
        self.assertNotEqual(actual,HISTORICAL_POLICY_SHA)
        provider=Fake([])
        with patch.object(provider,'observe',side_effect=AssertionError('UNAUTHORIZED_OBSERVE')) as observe:
            with self.assertRaisesRegex(a.Hold,'SEALED_STAGE_DRIFT'):
                a.run(provider,allow_apply=True)
            observe.assert_not_called()
        self.assertEqual(provider.attempts,0)

    def test_other_policy_drift_holds_before_provider_io(self):
        provider=Fake([])
        with patch.object(runner,'analysis_fingerprint',return_value='f'*64), \
             patch.object(provider,'observe',side_effect=AssertionError('UNAUTHORIZED_OBSERVE')) as observe:
            with self.assertRaisesRegex(a.Hold,'SEALED_STAGE_DRIFT'):
                a.run(provider,allow_apply=True)
            observe.assert_not_called()
        self.assertEqual(provider.attempts,0)

    def test_tampered_stage_body_holds_before_provider_io(self):
        with patch.object(runner,'analysis_fingerprint',return_value=HISTORICAL_POLICY_SHA):
            captured=stage.capture_actual_call()
        captured['envelope']['body']['requests'][0]['updateCells']['rows'][0]['values'][0]['userEnteredValue']['stringValue']='TAMPERED'
        provider=Fake([])
        with patch.object(stage,'capture_actual_call',return_value=captured), \
             patch.object(provider,'observe',side_effect=AssertionError('UNAUTHORIZED_OBSERVE')) as observe:
            with self.assertRaisesRegex(a.Hold,'SEALED_STAGE_DRIFT'):
                a.run(provider,allow_apply=True)
            observe.assert_not_called()
        self.assertEqual(provider.attempts,0)

    def test_tampered_snapshot_holds_before_provider_io(self):
        with patch.object(runner,'analysis_fingerprint',return_value=HISTORICAL_POLICY_SHA):
            captured=stage.capture_actual_call()
        captured['envelope']['source_snapshot_sha']='0'*64
        provider=Fake([])
        with patch.object(stage,'capture_actual_call',return_value=captured), \
             patch.object(provider,'observe',side_effect=AssertionError('UNAUTHORIZED_OBSERVE')) as observe:
            with self.assertRaisesRegex(a.Hold,'SEALED_STAGE_DRIFT'):
                a.run(provider,allow_apply=True)
            observe.assert_not_called()
        self.assertEqual(provider.attempts,0)

    def test_actual_planner_committed(self):
        p=Fake([(a.DEADLINE+timedelta(seconds=1),row)])
        self.assertEqual(self.historical_run(p)['status'],'ALREADY_COMMITTED_READBACK_ONLY');self.assertEqual(p.attempts,0)
    def test_pending_expired(self):
        p=Fake([(a.DEADLINE,pending)])
        with self.assertRaises(a.Hold): self.historical_run(p,allow_apply=True)
        self.assertEqual(p.attempts,0)
    def test_pending_unapproved(self):
        p=Fake([(a.DEADLINE-timedelta(seconds=1),pending)])
        with self.assertRaises(a.Hold): self.historical_run(p)
        self.assertEqual(p.attempts,0)
    def test_lost_response_reconciles_once(self):
        p=Fake([(a.DEADLINE-timedelta(seconds=2),pending),(a.DEADLINE-timedelta(microseconds=1),row)],fail=True)
        self.assertEqual(self.historical_run(p,allow_apply=True)['status'],'EXACT_SYNTHETIC_COMMIT_READBACK');self.assertEqual(p.attempts,1)
    def test_lost_response_without_commit_holds(self):
        p=Fake([(a.DEADLINE-timedelta(seconds=2),pending),(a.DEADLINE,pending)],fail=True)
        with self.assertRaises(a.Hold): self.historical_run(p,allow_apply=True)
        self.assertEqual(p.attempts,1)
    def test_wrong_body_holds(self):
        p=Fake([(a.DEADLINE,{**row,'body_sha':'0'*64})])
        with self.assertRaises(a.Hold): self.historical_run(p)
        self.assertEqual(p.attempts,0)
if __name__=='__main__': unittest.main()
