"""Owner-authorized TECH forward-only removal; no live provider or sheet calls."""
import copy
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
import runner
import handoff_guard as h
import neon_shadow_v3 as n
import neon_private_ledger_v3 as ledger
import private_sheet_writer as writer
import emit_b_source_envelope as envelope
import preopen_a34 as preopen
import test_neon_shadow_v3 as old_neon
import test_neon_private_ledger_v3 as old_ledger
from performance_lab import private_flight_recorder as flight

DAY='2026-12-14'
PRE='2026-12-11'
WATCH=Path(__file__).with_name('nasdaq_watchlist_477.json')
RUN='https://github.com/gokaydonmez39-jpg/kripto-radar/actions/runs/999001'
NOW=datetime(2026,12,14,23,16,tzinfo=timezone.utc)

def scope(day):return runner.get_scope(watchlist_file=str(WATCH),asof=day)

def source_rows(day, syms, policy, run=RUN):
    m=runner.sha_symbols(syms);z=str(len(syms))
    return [day,'GitHub schedule VERIFIED IEX EOD',z,z,z,'0','TRUE','0',run,
            'scopeSHA='+m+';algorithmSHA='+policy+';source_event=schedule;NO_ORDERS; SHEETS_READBACK_REQUIRED; NOT_DEVICE_ACK']

class TechForwardRemoval(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.master=scope(DAY);cls.old=scope(PRE);cls.policy=runner.analysis_fingerprint()
        # Construct one complete 52-session fixture using exactly the original factor test path.
        dates=n.session_dates(DAY,NOW);cls.raw={};rows=[]
        for i,s in enumerate(cls.master):
            base=10+i*.05
            bars=[]
            for j,d in enumerate(dates):
                c=round(base+.045*j+.0002*i*j,6)
                bars.append({'timestamp':d+'T21:00:00Z','open':c-.02,'high':c+.16,'low':c-.16,'close':c,'volume':float(1000000+3*i+j*10)})
            cls.raw[s]=bars;m=n.indicators(bars)
            rows.append({'symbol':s,'asof_et':DAY,'decision':'ELE','close':round(m['close'],3),'atr14':round(m['atr14'],3),'sma20':round(m['sma20'],3),'sma50':round(m['sma50'],3),'prior_high20':round(m['prior_high20'],3),'rsi14':round(m['rsi14'],2),'relative_iex_volume':round(m['rvol20'],3)})
        cls.snap={'schema':'XRAY_PERSONAL_SWING_V3','feed':'ALPACA_IEX_DAILY_ONE_EXCHANGE','asof_et':DAY,'scope_sha256':runner.sha_symbols(cls.master),'analysis_fingerprint_sha256':cls.policy,'requested_symbols':476,'processed_symbols':476,'valid_data_symbols':476,'remaining_symbols':0,'insufficient_data_symbols':0,'coverage_complete':True,'valid_data_coverage_complete':True,'new_signal_publishable':True,'not_broker':True,'auto_trading':False,'orders_sent':0,'failed_groups':[],'counts':{'START':476,'TEKNIK_AL_ADAYI':0,'YAKIN_IZLE':0,'ELE':476,'VERI_YETERSIZ':0},'rows':rows}
        cls.shadow=n.evaluate(cls.snap,cls.master,cls.raw,expected_policy_sha=cls.policy,now_utc=NOW,source_event='schedule')
    def test_exact_forward_removal_no_replacement(self):
        self.assertEqual(len(self.old),477);self.assertIn('TECH',self.old)
        self.assertEqual(self.master,[s for s in self.old if s!='TECH']);self.assertEqual(len(self.master),476)
        self.assertEqual(scope('2026-12-15'),self.master)
        self.assertEqual(runner.sha_symbols(self.old),envelope.A_SCOPE)
        self.assertEqual(runner.sha_symbols(self.master),envelope.A_TECH_SCOPE)
        self.assertEqual(self.policy,envelope.A_TECH_ALGO)
        self.assertEqual(flight.PIT_TECH_SHA,(envelope.A_TECH_SCOPE,envelope.A_TECH_ALGO))
    def test_registry_tamper_and_missing_rejected(self):
        original=json.loads(WATCH.read_text())
        for bad in ([],[dict(runner.TECH_REMOVAL,symbol='AAPL')]):
            x=copy.deepcopy(original);x['point_in_time_symbol_removals']=bad
            with tempfile.TemporaryDirectory() as d:
                p=Path(d)/'list.json';p.write_text(json.dumps(x))
                with self.assertRaises(ValueError):runner.get_scope(watchlist_file=str(p),asof=DAY)
    def test_handoff_and_sheet_scan_476(self):
        result=h.validate_snapshot(self.snap,self.master,scope_sha=runner.sha_symbols(self.master),policy_sha=self.policy)
        self.assertEqual(result['universe_valid'],476)
        plan=writer.plan(self.snap,[list(writer.CANDIDATE_HEADER)],[list(writer.SCAN_HEADER)],RUN)
        self.assertEqual(plan['scan_rows'][0][2:7],['476']*3+['0','TRUE'])
    def test_partial_or_old_denominator_never_pass(self):
        for symbols,count,day in ((self.master[:-1],475,DAY),(self.master,476,PRE),(self.old,477,DAY)):
            snap=copy.deepcopy(self.snap);snap['asof_et']=day;snap['requested_symbols']=snap['processed_symbols']=snap['valid_data_symbols']=count
            with self.assertRaises(h.HandoffInvalid):h.validate_snapshot(snap,symbols,scope_sha=runner.sha_symbols(symbols),policy_sha=self.policy)
    def test_neon_476_real_factor_oracle(self):
        self.assertEqual(self.shadow['counts']['scored'],476)
        self.assertEqual({r['rank'] for r in self.shadow['rows']},set(range(1,477)))
        self.assertEqual({r['symbol'] for r in self.shadow['rows']},set(self.master))
        self.assertFalse(self.shadow['notification_sent']);self.assertEqual(self.shadow['orders_sent'],0)
    def test_mixed_history_preserves_477_and_appends_476(self):
        old=old_ledger.fixture();oldrows=ledger.plan(old_ledger.ASOF,old_ledger.RUN,old_ledger.MASTER,old_ledger.POLICY,old_ledger.scans(),[list(ledger.HEADER)],old)['rows']
        archive=[list(ledger.HEADER)]+oldrows;before=copy.deepcopy(archive)
        scans=[list(writer.SCAN_HEADER),source_rows(DAY,self.master,self.policy)]
        out=ledger.plan(DAY,RUN,self.master,self.policy,scans,archive,self.shadow)
        self.assertEqual(archive,before);self.assertEqual(len(out['rows']),476)
        self.assertNotIn('TECH',{r[2] for r in out['rows']})
        new=archive+out['rows'];r=ledger.plan(DAY,RUN,self.master,self.policy,scans,new,self.shadow)
        self.assertEqual(r['rows'],[]);self.assertEqual(r['scored'],476)
        with self.assertRaises(ledger.NeonLedgerHold):ledger.previous_archive(new[:-1],DAY,self.master)
    def test_a34_476_and_bad_old_hash(self):
        scans=[list(writer.SCAN_HEADER),source_rows(DAY,self.master,self.policy)]
        self.assertEqual(preopen.validate_scope_and_scan(self.master,scans,DAY,runner.sha_symbols(self.master),self.policy),0)
        bad=copy.deepcopy(scans);bad[-1][2:5]=['477']*3
        with self.assertRaises(preopen.PreopenBlocked):preopen.validate_scope_and_scan(self.master,bad,DAY,runner.sha_symbols(self.master),self.policy)
    def test_exact_masked_receipt_date_count(self):
        x=dict(asof_et=DAY,neon_shadow=dict(asof=DAY,notification_sent=False,orders_sent=0,scored=476,status='NEON_SHADOW_477_READY_PRIVATE_NO_DELIVERY'),new_entries=0)
        text=json.dumps(x).replace('{','***').replace('}','***')
        self.assertEqual(envelope.a_receipt_object(text),x)
        self.assertIsNone(envelope.a_receipt_object(text.replace('"scored": 476','"scored": 477')))
