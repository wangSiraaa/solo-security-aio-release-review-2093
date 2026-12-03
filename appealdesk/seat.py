"""盲改席独立持有的三项闸门与成绩订正联签发。

盲改席不接触学员具名身份：它消费去名复核件，依次核验
  1. 学员申诉许可（``appeal-permissions.json``）；
  2. 改卷教师不在有效回避名单（``recusal-list.json``）；
  3. 本周期复核课时余额（``quota.json``）；
全部通过且确有一笔改卷形成分数差，才用席位密钥签发
``CORR-SLIP`` 成绩订正联。订正联只带匿名件号与案件指针 ``case_key``，
具名映射留在兑现入口侧的身份库。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .ledger import AppealLedger
from .model import read_json, utc_now, write_json
from .sealing import SeatSeal


class GateError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class SeatGate:
    def __init__(self, desk: Path, state_dir: Path | str | None = None):
        self.desk = Path(desk)
        self.state_dir = Path(state_dir) if state_dir else self.desk / "seat-state"
        self.permissions = read_json(self.state_dir / "appeal-permissions.json")
        self.quota_doc = read_json(self.state_dir / "quota.json")

    def check_appeal_permission(self, student_id: str, exam_id: str) -> dict[str, Any]:
        for perm in self.permissions.get("permissions", []):
            if perm.get("student_id") != student_id:
                continue
            if not perm.get("allowed"):
                raise GateError("APPEAL_PERMISSION_DENIED",
                                f"{student_id} 申诉许可被拒：{perm.get('deny_reason', 'not allowed')}")
            if exam_id not in perm.get("window_exam_ids", []):
                raise GateError("APPEAL_PERMISSION_SCOPE_MISMATCH",
                                f"许可 {perm['permission_id']} 不覆盖 {exam_id}")
            return {"ok": True, "permission_id": perm["permission_id"]}
        raise GateError("APPEAL_PERMISSION_NOT_FOUND", f"未找到 {student_id} 的申诉许可")

    def check_grader_recusal(self, teacher_id: str, *, batch_id: str | None = None,
                             session_id: str | None = None) -> dict[str, Any]:
        from .booklet import teacher_recused

        entry = teacher_recused(self.state_dir, teacher_id, batch_id=batch_id, session_id=session_id)
        if entry is not None:
            raise GateError(
                "GRADER_RECUSED",
                f"唯一/当值教师 {teacher_id} 处于临时回避 {entry.get('recusal_id')}：{entry.get('reason')}",
            )
        return {"ok": True, "teacher_id": teacher_id, "recusal_entry": None}

    def check_quota(self, units: int = 1) -> dict[str, Any]:
        policy = self.quota_doc["policy"]
        remaining = int(policy["max_review_units"]) - int(self.quota_doc.get("consumed_units", 0))
        if remaining < units:
            raise GateError("QUOTA_EXHAUSTED",
                            f"本周期复核课时不足：剩余 {remaining}，需要 {units}")
        return {"ok": True, "remaining_before": remaining, "units": units}

    def consume_quota(self, *, case_id: str, anon_no: str, grade_id: str, units: int = 1) -> dict[str, Any]:
        self.check_quota(units)
        self.quota_doc["consumed_units"] = int(self.quota_doc.get("consumed_units", 0)) + units
        self.quota_doc.setdefault("consumptions", []).append(
            {"at": utc_now(), "case_id": case_id, "anon_no": anon_no, "grade_id": grade_id, "units": units}
        )
        write_json(self.state_dir / "quota.json", self.quota_doc)
        return {"consumed_units": self.quota_doc["consumed_units"],
                "max": self.quota_doc["policy"]["max_review_units"]}

    def snapshot(self) -> dict[str, Any]:
        return {"state_dir": str(self.state_dir),
                "consumed_units": self.quota_doc.get("consumed_units", 0),
                "max_review_units": self.quota_doc["policy"]["max_review_units"]}


def compute_correction(*, teacher_awarded: int, original_awarded: int, points: int,
                       total_before: int) -> dict[str, Any]:
    """盲改得分 vs 原判：只有分数差才形成订正联。"""
    delta_item = int(teacher_awarded) - int(original_awarded)
    total_after = int(total_before) + delta_item
    return {
        "points": points,
        "original_item_awarded": int(original_awarded),
        "blind_item_awarded": int(teacher_awarded),
        "item_delta": delta_item,
        "total_before": int(total_before),
        "total_after": int(total_after),
        "total_delta": delta_item,
        "has_correction": delta_item != 0,
    }


def issue_correction_slip(
    desk: Path,
    case_dir: Path | str,
    *,
    appeal_id: str,
    batch_id: str,
    anon_no: str,
    case_key: str,
    correction: dict[str, Any],
    pinned: dict[str, Any],
    grade_row: dict[str, Any],
    slip_seq: int,
    ledger: AppealLedger,
) -> dict[str, Any]:
    """签发成绩订正联（签章），写入 case 目录并登记哈希链。"""
    case_dir = Path(case_dir)
    slip_id = f"CORR-SLIP-20261203-{slip_seq:03d}"
    payload = {
        "slip_id": slip_id,
        "slip_kind": "CLASSROOM_GRADING_CORRECTION",
        "issued_by": "本馆·盲改席（BLIND-SEAT）",
        "appeal_id": appeal_id,
        "batch_id": batch_id,
        "anon_no": anon_no,
        "case_key": case_key,
        "correction": correction,
        "pinned_version": {
            "list_id": pinned["list_id"],
            "version": pinned["version"],
            "fragment_id": pinned["fragment_id"],
            "fragment_sha256": pinned["fragment_sha256"],
            "rule": "考试当时实际装包还原版本；后来同名修正未采用",
        },
        "blind_grade": {
            "grade_id": grade_row["grade_id"],
            "grader_teacher_id": grade_row["teacher_id"],
            "verdict": grade_row["verdict"],
            "assignment_token": grade_row["assignment_token"],
        },
        "redeem_rule": "仅限该考试的原任课/原阅卷教师在本馆兑现入口凭联兑现；具名身份由兑现入口按 case_key 查回",
        "status": "ISSUED",
        "issued_at": utc_now(),
    }
    seal = SeatSeal(desk)
    sealed = seal.sign_payload(payload)
    write_json(case_dir / "slip.json", sealed)
    ledger.append("slip_issued", {
        "slip_id": slip_id, "appeal_id": appeal_id, "batch_id": batch_id, "anon_no": anon_no,
        "case_key": case_key, "correction": correction,
        "pinned_fragment_sha256": pinned["fragment_sha256"],
        "slip_signature_verified": SeatSeal(desk).verify(sealed)["ok"],
    }, case_id=appeal_id)
    return sealed
