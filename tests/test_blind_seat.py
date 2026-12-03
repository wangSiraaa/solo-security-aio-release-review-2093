"""盲改席申诉演练台的端到端与闸门单元测试。

运行：
    python3 -m unittest discover -s tests -v
或：
    python3 -m unittest tests.test_blind_seat -v
"""
from __future__ import annotations

import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from appealdesk import cli as appealdesk_cli
from appealdesk.booklet import DuplicateGradeError, ingest_grade, read_jsonl_safe
from appealdesk.drill import run_all
from appealdesk.evidence import restore_evidence
from appealdesk.ledger import AppealLedger
from appealdesk.model import T_EXAM_A, read_json, write_json
from appealdesk.sealing import SeatSeal
from appealdesk.seat import GateError, SeatGate
from appealdesk.world import ENV_A_ID, ENV_B_ID, bootstrap_desk


class BlindSeatDrillTests(unittest.TestCase):
    desk: Path
    report: dict

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.mkdtemp(prefix="appeal-desk-test-")
        cls.desk = Path(cls.tmp) / "appeal-desk"
        bootstrap_desk(cls.desk)
        cls.report = run_all(cls.desk)

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, ignore_errors=True)

    # ---- 总判定与四个场景 ----
    def test_00_report_all_assertions_pass(self) -> None:
        failed = [a["name"] for a in self.report["assertions"] if not a["passed"]]
        self.assertTrue(self.report["ok"], f"failed assertions: {failed}")
        self.assertGreaterEqual(len(self.report["assertions"]), 20)

    def test_01_s1_real_correction_lands_on_named_exam(self) -> None:
        s1 = self.report["scenarios"]["S1_LEGAL_CLEAN"]
        self.assertEqual(s1["status"], "CORRECTION_ISSUED_AND_REDEEMED")
        landing = s1["landing"]
        self.assertEqual(landing["student_name"], "林知夏")
        self.assertEqual(landing["student_id"], "STU-XG-3017")
        self.assertEqual(landing["exam_id"], "EXAM-XG-C3-YW-20261128-P2")
        self.assertEqual(landing["score"]["total_before"], 78)
        self.assertEqual(landing["score"]["total_after"], 82)
        self.assertEqual(landing["score"]["delta"], 4)
        # 成绩账上确实有兑现事件与当前总分。
        exam = read_json(self.desk / "exams" / "EXAM-XG-C3-YW-20261128-P2.json")
        self.assertEqual(exam["student_current_scores"]["STU-XG-3017"]["total"], 82)
        self.assertTrue(any(e["type"] == "CORRECTION_REDEEMED" for e in exam["score_ledger_events"]))

    def test_02_s2_swap_package_blocks_current_value(self) -> None:
        s2 = self.report["scenarios"]["S2_ENV_SWAP"]
        self.assertEqual(s2["status"], "NOT_GRADED_EVIDENCE_VERSION_UNRESOLVED")
        self.assertFalse(s2["slip_issued"])
        self.assertIn("ONLY_LATER_CURRENT_VERSION_PRESENT", s2["reason_codes"])
        self.assertTrue(any(c["version"] == "1.1.0" for c in s2["observed_current_value"]))
        self.assertFalse((self.desk / "cases" / "S2-ENV-SWAP" / "slip.json").exists())
        # 直接复核证据判定：B 包还原不出考试当时版本。
        ev = restore_evidence(self.desk, environment=ENV_B_ID, word="2013", exam_held_at=T_EXAM_A)
        self.assertEqual(ev["status"], "EVIDENCE_UNRESOLVED_VERSION")
        self.assertFalse(ev["adjudication_allowed"])
        self.assertIsNone(ev["pinned_fragment"])

    def test_03_s3_recusal_blocks_slip(self) -> None:
        s3 = self.report["scenarios"]["S3_RECUSAL_GATE"]
        self.assertEqual(s3["status"], "NOT_GRADED_RECUSAL_NO_ELIGIBLE_GRADER")
        self.assertEqual(s3["block_reason"]["error_code"], "GRADER_RECUSED")
        self.assertFalse(s3["slip_issued"])
        self.assertEqual(s3["quota_consumed"], 0)
        self.assertFalse((self.desk / "cases" / "S3-RECUSAL-GATE" / "slip.json").exists())
        self.assertFalse((self.desk / "cases" / "S3-RECUSAL-GATE" / "batch" / "grades.jsonl").exists())
        # 隔离席位状态中 T-101 被回避、T-103 不受影响。
        state3 = self.desk / "cases" / "S3-RECUSAL-GATE" / "seat-state"
        gate = SeatGate(self.desk, state_dir=state3)
        with self.assertRaises(GateError) as ctx:
            gate.check_grader_recusal("EXT-T-101", session_id="S3-SOLE-GRADER")
        self.assertEqual(ctx.exception.code, "GRADER_RECUSED")
        self.assertEqual(gate.check_grader_recusal("EXT-T-103", session_id="S3-SOLE-GRADER")["ok"], True)

    def test_04_s4_stranger_student_entry_corrects(self) -> None:
        s4 = self.report["scenarios"]["S4_STRANGER_ENTRY"]
        self.assertEqual(s4["status"], "CORRECTION_ISSUED_AND_REDEEMED")
        landing = s4["landing"]
        self.assertEqual(landing["student_name"], "苏晚")
        self.assertEqual(landing["exam_id"], "EXAM-XG-C3-YW-20261130-P1")
        self.assertEqual((landing["score"]["total_before"], landing["score"]["total_after"]), (85, 89))
        exam = read_json(self.desk / "exams" / "EXAM-XG-C3-YW-20261130-P1.json")
        self.assertEqual(exam["student_current_scores"]["STU-XG-3091"]["total"], 89)

    # ---- 批次回避重派与防重复 ----
    def test_05_batch_a_unique_grades_and_no_regrade_of_old_piece(self) -> None:
        audit = read_json(self.desk / "cases" / "S1-LEGAL-CLEAN" / "batch-audit.json")
        self.assertTrue(audit["ok"], audit)
        self.assertEqual(audit["grade_rows"], 8)
        self.assertEqual(audit["duplicate_anons"], {})
        rows = read_jsonl_safe(self.desk / "cases" / "S1-LEGAL-CLEAN" / "batch" / "grades.jsonl")
        by_anon = {}
        for row in rows:
            by_anon.setdefault(row["anon_no"], []).append(row)
        self.assertEqual(len(by_anon), 8)
        self.assertEqual([r["teacher_id"] for r in by_anon["ANON-0005"]], ["EXT-T-102"])
        self.assertEqual([r["teacher_id"] for r in by_anon["ANON-0006"]], ["EXT-T-103"])
        self.assertTrue(by_anon["ANON-0006"][0]["assignment_token"].endswith("-R2"))
        # 直接再次摄入同一件 → 重复拒绝。
        with self.assertRaises(DuplicateGradeError):
            ingest_grade(self.desk / "cases" / "S4-STRANGER-ENTRY",
                         read_jsonl_safe(self.desk / "cases" / "S4-STRANGER-ENTRY" / "batch" / "grades.jsonl")[0],
                         state_dir=self.desk / "seat-state")

    # ---- 断联演练产物 ----
    def test_06_disconnect_drill_queued_and_flushed(self) -> None:
        disc = read_json(self.desk / "cases" / "S1-LEGAL-CLEAN" / "disconnect-drill.json")
        self.assertTrue(disc["outbox_flush_while_down"]["network_down"])
        self.assertEqual(disc["outbox_flush_while_down"]["pending"],
                         ["GRADE-BATCH-20261203-A-ANON-0007"])
        self.assertEqual(set(disc["outbox_flush_after_restore"]["delivered"]),
                         {"GRADE-BATCH-20261203-A-ANON-0007", "GRADE-BATCH-20261203-A-ANON-0008"})
        self.assertIn("NETWORK_UNAVAILABLE", disc["probes"]["mode_b_online_extract"])
        self.assertTrue((self.desk / "cases" / "S1-LEGAL-CLEAN" / "disconnect-outbox.jsonl").exists())

    # ---- 外校可见性 ----
    def test_07_external_packets_redacted_and_version_pinned(self) -> None:
        audit = read_json(self.desk / "exports" / "external-visibility-audit.json")
        self.assertTrue(audit["ok"], [h for p in audit["packets"] for h in p["forbidden_hits"]])
        sample = (self.desk / "exports" / "external-view-ANON-0003.md").read_text(encoding="utf-8")
        self.assertIn("FRAG-G2013-V100", sample)
        self.assertIn("对事物的要求高、要求严", sample)
        for forbidden in ("林知夏", "STU-XG-3017", "EXAM-XG-C3-YW-20261128-P2", "1.1.0",
                          "maint/gloss-2013-same-name-fix", "周砚秋", "CORR-SLIP"):
            self.assertNotIn(forbidden, sample, f"sample leaks {forbidden}")

    # ---- 签章/账本/CLI ----
    def test_08_slips_signature_and_ledger_chain(self) -> None:
        seal = SeatSeal(self.desk)
        for slip_path in sorted((self.desk / "cases").glob("*/slip.json")):
            doc = read_json(slip_path)
            self.assertTrue(seal.verify(doc)["ok"], slip_path)
        chain = AppealLedger(self.desk).verify_chain()
        self.assertTrue(chain["ok"], chain)

    def test_09_cli_verify_passes_and_redeem_is_one_shot(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = appealdesk_cli.main(["--desk", str(self.desk), "verify"])
        self.assertEqual(rc, 0, buf.getvalue()[-2000:])
        buf2 = io.StringIO()
        with contextlib.redirect_stdout(buf2):
            rc_redeem = appealdesk_cli.main(
                ["--desk", str(self.desk), "redeem", "--slip", "CORR-SLIP-20261203-001",
                 "--teacher", "T-XG-01"])
        self.assertEqual(rc_redeem, 2)
        self.assertIn("SLIP_ALREADY_REDEEMED", buf2.getvalue())

    # ---- 闸门专项：许可与课时 ----
    def test_10_permission_and_quota_gates(self) -> None:
        gate = SeatGate(self.desk)
        with self.assertRaises(GateError) as ctx:
            gate.check_appeal_permission("STU-XG-9999", "EXAM-OTHER")
        self.assertEqual(ctx.exception.code, "APPEAL_PERMISSION_DENIED")
        with self.assertRaises(GateError):
            gate.check_appeal_permission("STU-NOPE", "EXAM-OTHER")
        # 课时已用 10/20，仍可检查 1；构造满额状态验证耗尽拦截。
        self.assertTrue(gate.check_quota(1)["ok"])
        full_state = self.desk / "cases" / "S3-RECUSAL-GATE" / "seat-state"
        quota = read_json(full_state / "quota.json")
        quota["consumed_units"] = quota["policy"]["max_review_units"]
        write_json(full_state / "quota.json", quota)
        full_gate = SeatGate(self.desk, state_dir=full_state)
        with self.assertRaises(GateError) as ctx2:
            full_gate.check_quota(1)
        self.assertEqual(ctx2.exception.code, "QUOTA_EXHAUSTED")
        # 还原 S3 状态文件，避免影响其他测试（本类共享沙箱）。
        quota["consumed_units"] = 0
        write_json(full_state / "quota.json", quota)

    def test_11_evidence_pin_is_stable_and_uses_real_entry(self) -> None:
        from appealdesk.evidence import load_crosscheck

        xc = load_crosscheck(self.desk)
        ev_a = restore_evidence(self.desk, environment=ENV_A_ID, word="2013",
                                exam_held_at="2026-11-28", crosscheck=xc)
        ev_b = restore_evidence(self.desk, environment="env-a-exam-source", word="2013",
                                exam_held_at="2026-11-28", crosscheck=xc)
        self.assertEqual(ev_a["status"], "EVIDENCE_COMPLETE_SAME_VERSION")
        self.assertEqual(ev_a["pinned_fragment"]["fragment_sha256"],
                         ev_b["pinned_fragment"]["fragment_sha256"])
        self.assertEqual(ev_a["real_lookup_entry"]["returncode"], 0)
        self.assertEqual(ev_a["real_lookup_entry"]["result"]["dictionary_version"], "1.0.0")


if __name__ == "__main__":
    unittest.main(verbosity=2)
