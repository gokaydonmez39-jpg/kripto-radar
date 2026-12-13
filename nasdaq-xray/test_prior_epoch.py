import unittest
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit
import exchange_calendars as ec
from phoenix_sentinel import audit_prior_eod, GitHubReadOnly, session_context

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
if __name__=='__main__': unittest.main()
