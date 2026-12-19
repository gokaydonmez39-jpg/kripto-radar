"""Offline workflow regression: NEON shadow must never change primary EOD."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import daily_job
import runner
import neon_shadow_v3

ASOF='2026-11-19'
MASTER=runner.get_scope(
    watchlist_file=str(Path(__file__).with_name('nasdaq_watchlist_477.json')),
    asof=ASOF)

def accepted():
    return {'asof_et':ASOF,'processed_symbols':477,'valid_data_symbols':477,
            'insufficient_data_symbols':0,'remaining_symbols':0,
            'valid_data_coverage_complete':True,
            'scope_sha256':'a'*64,'analysis_fingerprint_sha256':'b'*64}

def journal_ok(*args,**kw):
    return {'new_signals':[],'followup_errors':[],'closed_signals':[]}


class NeonWiringTests(unittest.TestCase):
    def exercise(self, *, shadow, scan=None, provider=None, captured_count=2):
        calls=[]
        if provider is None:
            def provider(symbols,asof):
                calls.append(tuple(symbols))
                return {s:[] for s in symbols}
        def scanner(asof, symbols, directory, *, batch_size, max_batches, read_batch):
            if read_batch is not None:
                read_batch(symbols[:captured_count],asof)
            if isinstance(scan,Exception):
                raise scan
            return accepted() if scan is None else scan
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(daily_job.engine,'validate_asof',return_value=None),\
                 patch.object(daily_job.runner,'scan',side_effect=scanner),\
                 patch.object(daily_job.tracker,'process_snapshot',side_effect=journal_ok):
                result=daily_job.run_once(asof=ASOF,symbols=MASTER,
                      directory=directory,read_batch=provider,neon_shadow=shadow)
            self.assertFalse((Path(directory)/('neon_shadow_v3_'+ASOF+'.json')).exists())
        return result,calls

    def test_legacy_no_flag_keeps_existing_behavior(self):
        r,calls=self.exercise(shadow=False)
        self.assertTrue(r['final_ready'])
        self.assertNotIn('neon_shadow',r)
        self.assertEqual(len(calls),1)
        self.assertEqual(r['new_entries'],0)

    def test_enabled_shadow_bad_raw_does_not_block_primary(self):
        r,calls=self.exercise(shadow=True)
        self.assertTrue(r['final_ready'])
        self.assertEqual(r['neon_shadow']['status'],'NEON_SHADOW_HOLD_NO_DELIVERY')
        self.assertFalse(r['neon_shadow']['notification_sent'])
        self.assertEqual(len(calls),1)

    def test_shadow_success_never_changes_primary_outcome(self):
        fake={'status':'NEON_SHADOW_477_READY_PRIVATE_NO_DELIVERY',
              'scored':477,'asof':ASOF,'orders_sent':0,'notification_sent':False}
        # A mocked successful finisher is reachable only with full capture.
        # Empty row lists are wiring fixtures; this is not factor acceptance.
        primary,primary_calls=self.exercise(shadow=False,captured_count=477)
        with patch.object(neon_shadow_v3.Capture,'finish',return_value=fake) as finish:
            r,calls=self.exercise(shadow=True,captured_count=477)
        finish.assert_called_once()
        self.assertEqual(r['neon_shadow'],fake)
        self.assertEqual({k:v for k,v in r.items() if k!='neon_shadow'},primary)
        self.assertTrue(r['final_ready'])
        self.assertEqual(calls,primary_calls)
        self.assertEqual(calls,[tuple(MASTER)])

    def test_primary_final_with_partial_capture_never_calls_finisher(self):
        # One missing symbol must remain HOLD even if primary checkpoint is FINAL.
        with patch.object(neon_shadow_v3.Capture,'finish') as finish:
            r,calls=self.exercise(shadow=True,captured_count=476)
        finish.assert_not_called()
        self.assertTrue(r['final_ready'])
        self.assertEqual(r['neon_shadow']['status'],'NEON_SHADOW_HOLD_NO_DELIVERY')
        self.assertEqual(r['neon_shadow']['reason'],'RAW_BAR_UNIVERSE_INCOMPLETE')
        self.assertEqual(r['neon_shadow']['capture_scope_count'],476)
        self.assertEqual(r['neon_shadow']['scored'],0)
        self.assertFalse(r['neon_shadow']['notification_sent'])
        self.assertEqual(calls,[tuple(MASTER[:476])])

    def test_shadow_constructor_failure_uses_original_reader(self):
        with patch.object(neon_shadow_v3,'Capture',side_effect=RuntimeError('synthetic')):
            r,calls=self.exercise(shadow=True)
        self.assertTrue(r['final_ready'])
        self.assertEqual(r['neon_shadow']['scored'],0)
        self.assertEqual(len(calls),1)

    def test_primary_scan_failure_is_never_concealed(self):
        with self.assertRaisesRegex(RuntimeError,'PRIMARY_FAILURE'):
            self.exercise(shadow=True,scan=RuntimeError('PRIMARY_FAILURE'))

    def test_incomplete_primary_scan_never_claims_neon_ready(self):
        snap=accepted();snap['valid_data_coverage_complete']=False
        snap['valid_data_symbols']=476;snap['insufficient_data_symbols']=1
        r,calls=self.exercise(shadow=True,scan=snap)
        self.assertFalse(r['final_ready'])
        self.assertEqual(r['neon_shadow']['status'],'NEON_SHADOW_HOLD_NO_DELIVERY')
        self.assertEqual(len(calls),1)

    def test_public_summary_never_includes_symbols_or_raw_prices(self):
        r,calls=self.exercise(shadow=True)
        body=json.dumps(r,sort_keys=True)
        self.assertNotIn('"rows"',body)
        self.assertNotIn('sample_close',body)
        self.assertNotIn('data.alpaca.markets',body)

    def test_primary_source_read_error_stays_an_error(self):
        def failing_source(*args):
            raise PermissionError('PRIMARY_SOURCE_FAILURE')
        with self.assertRaisesRegex(PermissionError,'PRIMARY_SOURCE_FAILURE'):
            self.exercise(shadow=True,provider=failing_source)



class NeonArchiveRawOutcomeAcceptance(unittest.TestCase):
    """A green scheduled EOD cannot erase a failed advisory NEON step."""

    @staticmethod
    def workflow():
        return (Path(__file__).resolve().parent.parent/
                ".github/workflows/xray-personal-477-eod.yml").read_text(
                    encoding="utf-8")

    def test_neon_advisory_has_raw_outcome_and_separate_redacted_summary(self):
        w=self.workflow()
        marker="- name: Private NEON 477 full-row archive (advisory; NEVER AL, order or push)"
        summary="- name: Redacted NEON archive raw outcome (no private rows)"
        self.assertEqual(w.count(marker),1)
        self.assertEqual(w.count(summary),1)
        neon=w.split(marker,1)[1].split(summary,1)[0]
        self.assertIn("id: neon_private_archive",neon)
        self.assertIn("continue-on-error: true",neon)
        self.assertIn("archive_state=SKIPPED_NO_FINAL",neon)
        self.assertIn("archive_state=PRIVATE_READBACK_RETURNED",neon)
        after=w.split(summary,1)[1].split(
            "\n      - name: ",1)[0]
        self.assertIn("always() && github.event_name == 'schedule'",after)
        self.assertIn("steps.neon_private_archive.outcome",after)
        self.assertIn("steps.neon_private_archive.outputs.archive_state",after)
        self.assertIn("NEON_PRIVATE_ARCHIVE=FAILED_ADVISORY",after)
        self.assertIn("NEON_PRIVATE_ARCHIVE=SKIPPED_NO_FINAL",after)
        self.assertIn("NEON_PRIVATE_ARCHIVE=STEP_SUCCESS_READBACK_REPORTED",after)
        self.assertIn("NEON_PRIVATE_ARCHIVE=HOLD_UNVERIFIED_OUTCOME",after)
        self.assertIn("GITHUB_STEP_SUMMARY",after)
        self.assertNotIn("source_event=workflow_dispatch",after)
        self.assertNotIn("echo ${{",after)
        self.assertNotIn("curl ",after)
        self.assertNotIn("POST",after)

    def test_neon_status_does_not_claim_card_device_or_change_parent_gate(self):
        w=self.workflow()
        neon=w.split(
            "- name: Redacted NEON archive raw outcome (no private rows)",1)[1].split(
            "\n      - name: ",1)[0]
        self.assertNotIn("NEON_PRIVATE_ARCHIVE=DELIVERED",neon)
        self.assertNotIn("device_ack=true",neon)
        self.assertNotIn("if: failure()",neon)
        self.assertNotIn("exit 3",neon)


class PartialResearchIsolationTests(unittest.TestCase):
    """Synthetic factor and boundary tests; no provider or storage network."""
    @classmethod
    def setUpClass(cls):
        from test_neon_shadow_v3 import fixture, POLICY
        from datetime import datetime, timezone
        cls.asof='2026-12-18'
        cls.now=datetime(2026,12,18,23,16,tzinfo=timezone.utc)
        cls.policy=POLICY
        snap,raw=fixture()
        cls.master=[s for s in MASTER if s!='TECH']
        dates=neon_shadow_v3.session_dates(cls.asof,cls.now)
        cls.raw={s:[dict(b,timestamp=d+'T21:00:00Z') for b,d in zip(raw[s],dates)]
                 for s in cls.master}
        snap.update(asof_et=cls.asof,scope_sha256=neon_shadow_v3.scope_digest(cls.master,cls.asof),
                    requested_symbols=476,processed_symbols=476,valid_data_symbols=476,
                    coverage_complete=True,partial_scan=False)
        snap['rows']=[dict(r,asof_et=cls.asof) for r in snap['rows'] if r['symbol']!='TECH']
        snap['counts'].update(START=476,ELE=476)
        cls.full=snap
        cls.full_scores={r['symbol']:float(r['score']) for r in neon_shadow_v3.evaluate(
            snap,cls.master,cls.raw,expected_policy_sha=cls.policy,now_utc=cls.now,
            source_event='schedule')['rows']}

    def partial(self,num=1):
        snap=copy.deepcopy(self.full); raw=dict(self.raw)
        for r in snap['rows'][:num]:
            raw.pop(r['symbol']);r['decision']='VERI_YETERSIZ'
        snap.update(valid_data_coverage_complete=False,new_signal_publishable=False,
                    valid_data_symbols=476-num,insufficient_data_symbols=num)
        snap['counts'].update(ELE=476-num,VERI_YETERSIZ=num)
        return snap,raw

    def calculate(self,snap,raw,event='schedule'):
        import neon_partial_research
        return neon_partial_research.evaluate(snap,self.master,raw,
                    expected_policy_sha=self.policy,now_utc=self.now,source_event=event)

    def test_475_and_430_preserve_full_score_bounds_and_no_authority(self):
        for missing in (1,46):
            snap,raw=self.partial(missing)
            r=self.calculate(snap,raw)
            self.assertEqual(r['scored'],476-missing)
            self.assertEqual(r['missing'],missing)
            self.assertFalse(r['full_final'])
            self.assertFalse(r['production_decision_authority'])
            self.assertEqual(r['orders_sent'],0)
            self.assertEqual(len(r['quarantined_symbols']),missing)
            for row in r['rows']:
                self.assertLessEqual(float(row['score_lower']),self.full_scores[row['symbol']])
                self.assertGreaterEqual(float(row['score_upper']),self.full_scores[row['symbol']])
                self.assertIsNone(row['full_rank'])
                self.assertFalse(row['trade_authority'])

    def test_global_holds(self):
        for key,value in [('failed_groups',[{}]),('new_signal_publishable',True),
                          ('not_broker',False),('valid_data_symbols',474),
                          ('scope_sha256','f'*64),('remaining_symbols',1)]:
            snap,raw=self.partial()
            snap[key]=value
            with self.assertRaises(neon_shadow_v3.NeonHold):
                self.calculate(snap,raw)

    def test_tamper_missing_valid_raw_duplicate_or_manual(self):
        snap,raw=self.partial();raw.pop(next(iter(raw)))
        with self.assertRaises(neon_shadow_v3.NeonHold):self.calculate(snap,raw)
        snap,raw=self.partial();snap['rows'][1]=snap['rows'][0]
        with self.assertRaises(neon_shadow_v3.NeonHold):self.calculate(snap,raw)
        snap,raw=self.partial()
        with self.assertRaises(neon_shadow_v3.NeonHold):self.calculate(snap,raw,'workflow_dispatch')

    def test_full_cannot_use_partial_path(self):
        with self.assertRaises(neon_shadow_v3.NeonHold):
            self.calculate(self.full,self.raw)

    def test_private_ephemeral_wiring_preserves_primary_failure(self):
        import os
        snap,raw=self.partial()
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(daily_job.engine,'validate_asof',return_value=None), \
                 patch.object(daily_job.runner,'scan',side_effect=lambda a,s,d,**kw:
                        (kw['read_batch'](s,a),snap)[1]), \
                 patch.object(daily_job.runner,'analysis_fingerprint',return_value=self.policy), \
                 patch.object(neon_shadow_v3,'session_dates',return_value=neon_shadow_v3.session_dates(self.asof,self.now)), \
                 patch.dict(os.environ,{'GITHUB_EVENT_NAME':'schedule'}):
                result=daily_job.run_once(asof=self.asof,symbols=self.master,directory=directory,
                          read_batch=lambda group,day:raw,neon_shadow=True)
            self.assertFalse(result['final_ready'])
            self.assertEqual(result['neon_shadow']['scored'],0)
            self.assertEqual(result['partial_research']['scored'],475)
            self.assertFalse((Path(directory)/'latest.json').exists())
            data=json.loads((Path(directory)/('neon_partial_research_'+self.asof+'.json')).read_text())
            self.assertFalse(data['full_final'])
            self.assertNotIn('"symbol"',json.dumps(result))

if __name__=='__main__':
    unittest.main()
