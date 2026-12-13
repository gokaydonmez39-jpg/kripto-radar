import unittest
from datetime import datetime, timezone, timedelta
from urllib.parse import parse_qs, urlsplit
import exchange_calendars as ec
from phoenix_sentinel import audit_prior_eod, GitHubReadOnly, session_context, phase_context, phase_for_bounds, observe_intraday, observe_current_eod

class Receipt:
    @staticmethod
    def _same_run_identity(a,b): return a == b
    @staticmethod
    def validate(run,jobs,asof,now):
        return {'run_id':run['id'],'asof_et':asof,'fixture_only':True}

class PriorEpoch(unittest.TestCase):
    now=datetime(2026,12,14,14,0,tzinfo=timezone.utc)
    cal=ec.get_calendar('XNAS')
    def records(self, n=1, detail=None):
        row={'id':123,'event':'schedule','head_branch':'main'}
        calls=[]
        def get(path):
            calls.append(path)
            if '/workflows/' in path:
                self.assertEqual(parse_qs(urlsplit(path).query)['created'],['2026-12-11T21:45:00Z..2026-12-12T07:45:00Z'])
                return {'total_count':n,'workflow_runs':[dict(row,id=123+i) for i in range(n)]}
            if path.endswith('/123'): return row if detail is None else detail
            if path.endswith('/123/jobs?per_page=100'): return {'jobs':[]}
            self.fail('unexpected request')
        return get,calls
    def test_monday_uses_friday_exact_epoch(self):
        get,calls=self.records();r=audit_prior_eod('2026-12-11',self.now,self.cal,get,Receipt)
        self.assertEqual(r['asof_et'],'2026-12-11');self.assertEqual(len(calls),3)
    def test_ambiguous_does_not_fetch_detail(self):
        get,calls=self.records(2)
        with self.assertRaisesRegex(ValueError,'NOT_UNIQUE'):audit_prior_eod('2026-12-11',self.now,self.cal,get,Receipt)
        self.assertEqual(len(calls),1)
    def test_drift_does_not_fetch_jobs(self):
        get,calls=self.records(detail={'id':124})
        with self.assertRaisesRegex(ValueError,'DETAIL_DRIFT'):audit_prior_eod('2026-12-11',self.now,self.cal,get,Receipt)
        self.assertEqual(len(calls),2)
    def test_open_window_end(self):
        self.assertIsNotNone(session_context(datetime(2026,12,14,15,15,tzinfo=timezone.utc),self.cal))
        self.assertIsNone(session_context(datetime(2026,12,14,15,16,tzinfo=timezone.utc),self.cal))
    def test_forbidden_dispatch(self):
        with self.assertRaisesRegex(ValueError,'UNAUTHORIZED_READ_PATH'):GitHubReadOnly('fixture').get('/actions/workflows/xray-personal-477-eod.yml/dispatches')

class FullSession(unittest.TestCase):
    cal=ec.get_calendar('XNAS')
    def dt(self, day, h, m=0, s=0):
        return datetime.fromisoformat(day).replace(hour=h,minute=m,second=s,tzinfo=timezone.utc)
    def phase(self, day, h, m=0, s=0):
        c=phase_context(self.dt(day,h,m,s), self.cal)
        return c[2] if c else None
    def test_all_boundaries(self):
        day='2026-12-14'
        rows=[(12,59,59,None),(13,0,0,'OPENING'),(15,15,0,'OPENING'),
              (15,15,1,'INTRADAY'),(20,44,59,'INTRADAY'),(20,45,0,'CLOSING'),
              (21,30,0,'CLOSING'),(21,30,1,'EOD_WAIT'),(22,29,59,'EOD_WAIT'),
              (22,30,0,'EOD'),(23,30,0,'EOD'),(23,30,1,None)]
        for h,m,s,expected in rows:
            with self.subTest(h=h,m=m,s=s): self.assertEqual(self.phase(day,h,m,s),expected)
    def test_exact_slots(self):
        from collections import Counter
        start=self.dt('2026-12-14',13)
        counts=Counter(phase_context(start+timedelta(minutes=15*i),self.cal)[2] for i in range(43))
        self.assertEqual(counts,{'OPENING':10,'INTRADAY':21,'CLOSING':4,'EOD_WAIT':3,'EOD':5})
    def test_summer_shift(self):
        self.assertEqual(self.phase('2026-07-13',12),'OPENING')
        self.assertEqual(self.phase('2026-07-13',11,59,59),None)
        self.assertEqual(self.phase('2026-07-13',22,30),'EOD')
    def test_early_close(self):
        self.assertEqual(self.phase('2026-11-27',17,45),'CLOSING')
        self.assertEqual(self.phase('2026-11-27',19,30),'EOD')
        self.assertIsNone(self.phase('2026-11-27',20,30,1))
    def test_closed_days(self):
        for day in ('2026-12-13','2026-12-25','2026-11-26'):
            with self.subTest(day=day): self.assertIsNone(self.phase(day,14))
    def test_naive_time_rejected(self):
        with self.assertRaisesRegex(ValueError,'TIMEZONE_REQUIRED'):
            phase_context(datetime(2026,12,14,14),self.cal)
    def test_invalid_bounds(self):
        t=self.dt('2026-12-14',14)
        with self.assertRaisesRegex(ValueError,'SESSION_BOUNDS_INVALID'):
            phase_for_bounds(t,t,t)
    def test_turkey_midnight_session_binding(self):
        from zoneinfo import ZoneInfo
        now=self.dt('2026-12-14',22,30)
        self.assertEqual(now.astimezone(ZoneInfo('Europe/Istanbul')).isoformat(),'2026-12-15T01:30:00+03:00')
        self.assertEqual(phase_context(now,self.cal),('2026-12-14','2026-12-11','EOD'))
    def test_provisional_only_observed_range(self):
        now=self.dt('2026-12-14',22,30)
        row={'id':123,'event':'schedule','head_branch':'main'}
        calls=[]
        def get(path):
            calls.append(path)
            if '/workflows/' in path:
                self.assertEqual(parse_qs(urlsplit(path).query)['created'],['2026-12-14T21:45:00Z..2026-12-14T22:30:00Z'])
                return {'total_count':1,'workflow_runs':[row]}
            return row if path.endswith('/123') else {'jobs':[]}
        with self.assertRaisesRegex(ValueError,'WINDOW_NOT_COMPLETE'):
            audit_prior_eod('2026-12-14',now,self.cal,get,Receipt)
        self.assertEqual(calls,[])
        self.assertEqual(audit_prior_eod('2026-12-14',now,self.cal,get,Receipt,provisional=True)['asof_et'],'2026-12-14')
        self.assertEqual(len(calls),3)
    def test_before_eod_cutoff_no_query(self):
        with self.assertRaisesRegex(ValueError,'WINDOW_NOT_COMPLETE'):
            audit_prior_eod('2026-12-14',self.dt('2026-12-14',21,44),self.cal,lambda _: self.fail('premature IO'),Receipt,provisional=True)
    def test_intraday_metadata_only(self):
        class Reader:
            def snapshot(self,mapping):
                return True,{}, {'orchestrator':{'asof_et':'2026-12-11'},'terminal':{'asof_et':'2026-12-11','execution':'NONE','real_money':'NO-GO'}},'a'*40
        r=observe_intraday(Reader(),'2026-12-14','2026-12-11',self.dt('2026-12-14',17),'a'*40)
        self.assertEqual(r['status'],'INTRADAY_METADATA_SCOPED_OK'); self.assertFalse(r['live_feed_verified']); self.assertEqual(r['full_final'],'HOLD')
        r=observe_intraday(Reader(),'2026-12-14','2026-12-11',self.dt('2026-12-14',17),'b'*40)
        self.assertEqual(r['status'],'INTRADAY_METADATA_HOLD')
    def test_eod_provisional_not_acceptance(self):
        from unittest.mock import patch
        class Reader:
            def head(self): return 'a'*40
            def get(self,path): self.fail('unexpected IO')
        witness={'status':'PRIMARY_EOD_SIX_JOB_PROVEN_GH_ONLY','asof_et':'2026-12-14','run_id':123,'source_event':'schedule','orders':False,'ab_release_authorized':False,'device_ack':'UNKNOWN'}
        with patch('phoenix_sentinel.audit_prior_eod',return_value=witness):
            r=observe_current_eod(Reader(),'2026-12-14','2026-12-11','EOD',self.dt('2026-12-14',22,30),self.cal,Receipt,'a'*40)
            self.assertEqual(r['status'],'CURRENT_EOD_SIX_JOBS_OBSERVED_PROVISIONAL')
            self.assertFalse(r['eod_window_complete']); self.assertEqual(r['full_final'],'HOLD'); self.assertFalse(r['private_sheet_verified'])
            witness['asof_et']='2026-12-11'
            r=observe_current_eod(Reader(),'2026-12-14','2026-12-11','EOD',self.dt('2026-12-14',22,30),self.cal,Receipt,'a'*40)
            self.assertFalse(r['eod_receipt_observed'])

if __name__=='__main__': unittest.main()
