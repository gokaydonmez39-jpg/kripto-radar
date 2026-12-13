import copy
import unittest
from datetime import datetime, timezone
from phoenix_sentinel import classify, session_context, price_binding, GitHubReadOnly, unique_json

class Sentinel(unittest.TestCase):
    def base(self):
        return {'session_et':'2026-12-14','prior_completed_asof_et':'2026-12-11',
                'main_sha':'a'*40,'main_stable':True,'price_consistent':True,'price_asof_et':'2026-12-11',
                'resolver_asof_et':'2026-12-11','chain':{'root_asof_et':'2026-12-11',
                'master_asof_et':'2026-12-11','price_resolver_exact_current':True,
                'price_symbol_local_unknown_count':530,'price_symbol_local_blocked_count':0,
                'master_unknown_count':65,'issues':['PRICE_SYMBOL_LOCAL_UNKNOWN_PRESENT'],
                'status':'OPEN_INCIDENTS_FAIL_CLOSED','execution':'NONE','real_money':'NO-GO',
                'unknown_never_pass':True,'canonical_terminal_asof_et':'2026-10-07'}}
    def test_exact_known_unknown(self):
        r=classify(self.base()); self.assertEqual(r['gates']['GLOBAL_PRICE']['code'],'PRICE_UNRESOLVED'); self.assertEqual(r['gates']['GLOBAL_PRICE']['facts']['unknown'],530)
    def test_unstable_main(self):
        x=self.base(); x['main_stable']=False; self.assertEqual(classify(x)['gates']['GLOBAL_PRICE']['code'],'UPSTREAM_SNAPSHOT_UNVERIFIED')
    def test_wrong_asof(self):
        x=self.base(); x['price_asof_et']='2026-12-10'; x['chain']['price_symbol_local_unknown_count']=0; self.assertEqual(classify(x)['gates']['GLOBAL_PRICE']['state'],'HOLD')
    def test_no_false_numeric_zero(self):
        x=self.base(); x['chain']['price_symbol_local_unknown_count']=False; self.assertEqual(classify(x)['gates']['GLOBAL_PRICE']['state'],'HOLD')
    def test_duplicate_incident_identity(self):
        x=self.base(); a=classify(x); x['observed_at_utc']='changed'; b=classify(x); self.assertEqual(a['incidents'],b['incidents']); self.assertNotEqual(a['observation_sha256'],b['observation_sha256'])
    def test_eod_success_is_not_delivery(self):
        x=self.base(); x['eod']={'status':'PRIMARY_EOD_SIX_JOB_PROVEN_GH_ONLY','asof_et':'2026-12-11','run_id':22,'source_event':'schedule','orders':False,'ab_release_authorized':False,'device_ack':'UNKNOWN'}; r=classify(x); self.assertEqual(r['gates']['EOD']['state'],'PASS'); self.assertEqual(r['gates']['DEVICE']['state'],'HOLD'); self.assertEqual(r['full_final'],'HOLD')
    def test_ordinary_green_not_six_job_proof(self):
        x=self.base(); x['eod']={'status':'success','run_id':22}; self.assertEqual(classify(x)['gates']['EOD']['state'],'HOLD')
    def test_no_authority_from_zero_counts(self):
        x=self.base(); x['chain'].update(price_symbol_local_unknown_count=0,master_unknown_count=0); r=classify(x); self.assertEqual(r['gates']['GLOBAL_PRICE']['code'],'COVERAGE_ONLY'); self.assertEqual(r['production_release'],'NO-GO'); self.assertEqual(r['external_mutations'],0)
    def test_invalid_session(self):
        x=self.base(); x['prior_completed_asof_et']=x['session_et']; self.assertRaises(ValueError,classify,x)
    def test_raw_partition_binding(self):
        base={'asof_et':'2026-12-11','execution':'NONE','real_money':'NO-GO','unknown_never_pass':True}
        price=dict(base, source_master_queue_hash='q', source_master_count=1, results={'ABC':{'status':'UNKNOWN'}}, counts={'UNKNOWN':1}, unknown_count=1, blocked_count=0, unknown_symbols=['ABC'], blocked_symbols=[])
        resolver=dict(base, queue_hash='q', source_price_counts={'UNKNOWN':1}, price_unknown_count=1, price_blocked_count=0, price_unknown_symbols=['ABC'], price_blocked_symbols=[], source_price_blob_sha='a'*40)
        master=dict(base, queue_hash='q', queue_total=1, pass_symbols=['ABC'])
        blobs={'nasdaq-xray/canonical_current_price_dv30.json':'a'*40}
        self.assertTrue(price_binding(price,resolver,master,blobs))
        resolver['price_unknown_symbols']=['XYZ']; self.assertFalse(price_binding(price,resolver,master,blobs))
    def test_reject_other_read_path(self):
        self.assertRaises(ValueError, GitHubReadOnly('not-a-real-token').get, '/actions/workflows/anything/dispatches')
    def test_duplicate_json(self):
        self.assertRaises(ValueError, unique_json, b'{"a":1,"a":2}')
    def test_market_calendar(self):
        import exchange_calendars as ec
        c=ec.get_calendar('XNAS'); dt=lambda d:datetime.fromisoformat(d).astimezone(timezone.utc)
        self.assertEqual(session_context(dt('2026-12-14T14:00:00+00:00'),c),('2026-12-14','2026-12-11'))
        self.assertIsNone(session_context(dt('2026-12-13T14:00:00+00:00'),c)); self.assertIsNone(session_context(dt('2026-12-25T14:00:00+00:00'),c))

if __name__=='__main__': unittest.main()
