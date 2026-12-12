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
            "- name: Optional official 477 PIT-aware shadow ledger",1)[0]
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
            "- name: Optional official 477 PIT-aware shadow ledger",1)[0]
        self.assertNotIn("NEON_PRIVATE_ARCHIVE=DELIVERED",neon)
        self.assertNotIn("device_ack=true",neon)
        self.assertNotIn("if: failure()",neon)
        self.assertNotIn("exit 3",neon)

if __name__=='__main__':
    unittest.main()
