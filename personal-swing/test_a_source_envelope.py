"""Offline exact A source epoch and GitHub delimiter redaction tests."""
import json
import unittest
import emit_b_source_envelope as e


def receipt(asof, algo):
    n=476 if asof>=e.A_TECH_REMOVAL_CUTOVER else 477
    return dict(asof_et=asof, no_execution=True, final_ready=True,
                universe=n, processed=n, valid=n,
                invalid_or_missing=0, remaining=0, scope_sha256=e.A_TECH_SCOPE if n==476 else e.A_SCOPE,
                analysis_fingerprint_sha256=algo,
                neon_shadow=dict(asof=asof, notification_sent=False,
                                 orders_sent=0, scored=n,
                                 status="NEON_SHADOW_477_READY_PRIVATE_NO_DELIVERY"),
                new_entries=1)


def masked(obj):
    return json.dumps(obj).replace("{", "***").replace("}", "***")


class TestASourceEnvelope(unittest.TestCase):
    def test_exact_redaction_roundtrip(self):
        obj = receipt("2026-11-23", e.A_ALGO_NEXT)
        self.assertEqual(e.a_receipt_object(masked(obj)), obj)
        self.assertEqual(e.a_receipt_object(json.dumps(obj)), obj)

    def test_unknown_masked_scalar_unsafe_wrong_day_rejected(self):
        raw = masked(receipt("2026-11-23", e.A_ALGO_NEXT))
        for bad in (raw.replace("neon_shadow", "unknown_shadow"),
                    raw.replace('"scored": 477', '"scored": ***'),
                    raw.replace('"orders_sent": 0', '"orders_sent": 1'),
                    raw.replace('"notification_sent": false', '"notification_sent": true'),
                    raw.replace('"asof": "2026-11-23"', '"asof": "2026-11-20"')):
            with self.subTest(case=bad[:50]):
                self.assertIsNone(e.a_receipt_object(bad))

    def witness(self, asof, algo, *, duplicate=False, changes=None):
        names = e.NAMES[:3]
        job = {"started_at": "2026-11-24T06:00:00Z",
               "completed_at": "2026-11-24T07:00:00Z"}
        jobs = {n: job for n in names}
        t = "2026-11-24T06:01:00Z"
        line = lambda o: t+" "+masked(o)
        payload = receipt(asof, algo)
        payload.update(changes or {})
        scan = [line(payload),
                line(dict(asof_et=asof,status="AL_OUTBOX_PENDING_READBACK_PASS",
                          technical_al=1,messages_sent=0,device_ack=False,
                          new_pending=1,new_suppressed=0))]
        if duplicate:
            scan.append(scan[0])
        follow = [line(dict(asof_et=asof,status="PANEL_READBACK_PASS",device_ack=False)),
                  line(dict(asof_et=asof,status="LIFECYCLE_READBACK_PASS",device_ack=False,
                            notification_delivery="NOT_ATTEMPTED_BY_GITHUB",terminal_updates=1))]
        guard = [line(dict(last_verified_scan_asof=asof,schema="XRAY_PERSONAL_PRIVATE_EVIDENCE_AUDIT_V1",
                           status="READ_ONLY_EVIDENCE_AUDIT",execution="NONE",messages_sent=0,sheet_writes=0))]
        logs = dict(zip(names,map("\n".join,(scan,follow,guard))))
        proof = [{"lines":[[t,e.SCAN_MARK],[t,json.dumps({"candidates":1})]]},
                 {"lines":[]},{"lines":[[t,"unused"]]}]
        return e.a_supplement(jobs,logs,asof,proof)

    def test_epoch_forward_only_and_realistic_a_supplement(self):
        self.assertEqual(e.a_source_algo("2026-11-20"),e.A_ALGO)
        self.assertEqual(e.a_source_algo("2026-11-23"),e.A_ALGO_NEXT)
        self.assertEqual(self.witness("2026-11-23",e.A_ALGO_NEXT)["schema"],e.A_SCHEMA)
        self.assertEqual(self.witness("2026-11-20",e.A_ALGO)["schema"],e.A_SCHEMA)
        for asof, wrong in (("2026-11-23",e.A_ALGO),("2026-11-20",e.A_ALGO_NEXT)):
            with self.assertRaisesRegex(e.EvidenceError,"A_SOURCE_SCAN"):
                self.witness(asof,wrong)
        with self.assertRaisesRegex(e.EvidenceError,"A_SOURCE_SCAN"):
            self.witness("2026-11-23",e.A_ALGO_NEXT,duplicate=True)

    def test_checkpoint_exact_live_code_pin(self):
        import runner
        self.assertEqual(e.A_CHECKPOINT_CUTOVER,"2026-12-07")
        self.assertEqual(e.A_ALGO_CHECKPOINT,
                         "1d7bace2fca8f60bf74656c5818fe10a27e35c10bf2b261d1f090e046e355ff4")
        self.assertEqual(runner.analysis_fingerprint(),e.A_TECH_ALGO)

    def test_checkpoint_boundary(self):
        for day,algo in (("2026-12-04",e.A_ALGO_NEXT),
                         ("2026-12-06",e.A_ALGO_NEXT),
                         ("2026-12-07",e.A_ALGO_CHECKPOINT),
                         ("2026-12-08",e.A_ALGO_CHECKPOINT)):
            with self.subTest(day=day):
                self.assertEqual(e.a_source_algo(day),algo)
                self.assertEqual(self.witness(day,algo)["schema"],e.A_SCHEMA)

    def test_checkpoint_no_backdating(self):
        for day in ("2026-11-20","2026-11-23","2026-12-04","2026-12-06"):
            with self.subTest(day=day):
                with self.assertRaisesRegex(e.EvidenceError,"A_SOURCE_SCAN"):
                    self.witness(day,e.A_ALGO_CHECKPOINT)

    def test_checkpoint_reject_stale_and_unknown_hash(self):
        for algo in (e.A_ALGO,e.A_ALGO_NEXT,"f"*64):
            with self.subTest(algo=algo):
                with self.assertRaisesRegex(e.EvidenceError,"A_SOURCE_SCAN"):
                    self.witness("2026-12-07",algo)

    def test_checkpoint_reject_partial_scope_or_execution(self):
        for changes in ({"processed":475},{"valid":475},{"remaining":1},
                        {"scope_sha256":"f"*64},{"no_execution":False},
                        {"final_ready":False}):
            with self.subTest(changes=changes):
                with self.assertRaisesRegex(e.EvidenceError,"A_SOURCE_SCAN"):
                    self.witness("2026-12-07",e.A_ALGO_CHECKPOINT,changes=changes)

    def test_checkpoint_reject_duplicate_scan(self):
        with self.assertRaisesRegex(e.EvidenceError,"A_SOURCE_SCAN"):
            self.witness("2026-12-07",e.A_ALGO_CHECKPOINT,duplicate=True)


    def test_p0b_exact_live_code_and_cutover(self):
        import runner
        self.assertEqual(e.A_P0B_CUTOVER,"2026-12-14")
        self.assertEqual(e.A_P0B_ALGO,"df438deefba671da0c116a8c5fa62c258bde76e00c2a04c41694b2ceea1e0415")
        self.assertEqual(runner.analysis_fingerprint(),e.A_TECH_ALGO)

    def test_p0b_epoch_boundaries(self):
        for day,algo in (("2026-12-11",e.A_ALGO_CHECKPOINT),
                         ("2026-12-13",e.A_ALGO_CHECKPOINT),
                         (e.A_TECH_REMOVAL_CUTOVER,e.A_TECH_ALGO),("2026-12-15",e.A_TECH_ALGO)):
            with self.subTest(day=day):
                self.assertEqual(e.a_source_algo(day),algo)
                self.assertEqual(self.witness(day,algo)["schema"],e.A_SCHEMA)

    def test_p0b_reject_backdating_stale_and_unknown(self):
        for day,algo in (("2026-10-27",e.A_P0B_ALGO),("2026-11-23",e.A_P0B_ALGO),
                         ("2026-12-11",e.A_P0B_ALGO),("2026-12-13",e.A_P0B_ALGO),
                         (e.A_P0B_CUTOVER,e.A_ALGO_CHECKPOINT),(e.A_P0B_CUTOVER,e.A_P0B_ALGO),
                         (e.A_P0B_CUTOVER,"f"*64)):
            with self.subTest(day=day):
                with self.assertRaisesRegex(e.EvidenceError,"A_SOURCE_SCAN"):
                    self.witness(day,algo)

    def test_p0b_reject_partial_scope_execution_and_duplicate(self):
        for changes in ({"processed":475},{"valid":475},{"remaining":1},
                        {"scope_sha256":"f"*64},{"no_execution":False},{"final_ready":False}):
            with self.subTest(changes=changes):
                with self.assertRaisesRegex(e.EvidenceError,"A_SOURCE_SCAN"):
                    self.witness(e.A_TECH_REMOVAL_CUTOVER,e.A_TECH_ALGO,changes=changes)
        with self.assertRaisesRegex(e.EvidenceError,"A_SOURCE_SCAN"):
            self.witness(e.A_TECH_REMOVAL_CUTOVER,e.A_TECH_ALGO,duplicate=True)


if __name__ == "__main__":
    unittest.main()
