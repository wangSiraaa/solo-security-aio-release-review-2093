"""本馆兑现入口：订正联验签 → 按 case_key 查回学员具名身份 → 落成绩账。

盲改席全程只看匿名工件；学员姓名/学号/考试只在这里（兑现入口）被解析，
且兑现人必须是该次考试的原教师。兑现一次性，重复兑现被拒。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .ledger import AppealLedger
from .model import append_jsonl, ensure_dir, read_json, utc_now, write_json
from .sealing import SeatSeal


class RedemptionError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def load_vault(desk: Path) -> dict[str, Any]:
    return read_json(Path(desk) / "fixtures" / "vault" / "identity-vault.json")


def find_slip(desk: Path, slip_id: str) -> tuple[Path, dict[str, Any]]:
    for slip_path in sorted((Path(desk) / "cases").glob("*/slip.json")):
        doc = read_json(slip_path)
        if doc.get("slip_id") == slip_id:
            return slip_path, doc
    raise RedemptionError("SLIP_NOT_FOUND", f"找不到订正联 {slip_id}")


def _redemption_log_path(desk: Path) -> Path:
    return ensure_dir(Path(desk) / "vault") / "redemptions.jsonl"


def already_redeemed(desk: Path, slip_id: str) -> dict[str, Any] | None:
    path = _redemption_log_path(desk)
    if not path.exists():
        return None
    for line in path.read_text(encoding="utf-8").splitlines():
        record = __import__("json").loads(line)
        if record.get("slip_id") == slip_id and record.get("status") == "REDEEMED":
            return record
    return None


def redeem(
    desk: Path,
    *,
    slip: dict[str, Any] | None = None,
    slip_id: str | None = None,
    slip_path: Path | str | None = None,
    redeemer_teacher_id: str,
    redeemer_name: str | None = None,
    ledger: AppealLedger | None = None,
) -> dict[str, Any]:
    """兑现一笔订正联，把订正实际写到对应学员的对应考试成绩账上。"""
    desk = Path(desk)
    seal = SeatSeal(desk)

    if slip is None:
        if slip_path is not None:
            slip = read_json(slip_path)
            slip_id = slip.get("slip_id")
        elif slip_id is not None:
            _path, slip = find_slip(desk, slip_id)
        else:
            raise RedemptionError("BAD_REQUEST", "需要 slip/slip_id/slip_path 之一")

    verification = seal.verify(slip)
    if not verification["ok"]:
        raise RedemptionError("SLIP_SIGNATURE_INVALID", "订正联席位签名校验失败")
    sid = slip["slip_id"]

    prior = already_redeemed(desk, sid)
    if prior is not None:
        raise RedemptionError("SLIP_ALREADY_REDEEMED", f"{sid} 已于 {prior.get('redeemed_at')} 兑现，禁止重复兑现")

    vault = load_vault(desk)
    identity = vault["case_keys"].get(slip["case_key"])
    if identity is None:
        raise RedemptionError("CASE_KEY_UNKNOWN", f"身份库中无案件指针 {slip['case_key']}")

    if redeemer_teacher_id != identity["original_teacher_id"]:
        raise RedemptionError(
            "REDEEMER_NOT_ORIGINAL_TEACHER",
            f"兑现人 {redeemer_teacher_id} 不是 {identity['exam_id']} 的原阅卷教师 "
            f"{identity['original_teacher_id']}（{identity.get('original_teacher_name') or ''}）",
        )

    exam_path = Path(desk) / "exams" / f"{identity['exam_id']}.json"
    exam = read_json(exam_path)
    correction = slip["correction"]
    event = {
        "seq": len(exam["score_ledger_events"]) + 1,
        "at": utc_now(),
        "type": "CORRECTION_REDEEMED",
        "slip_id": sid,
        "redeemer_teacher_id": redeemer_teacher_id,
        "redeemer_name": redeemer_name,
        "resolved_identity_entry": {
            "student_id": identity["student_id"],
            "student_name": identity["student_name"],
            "exam_id": identity["exam_id"],
            "item_ref": identity["item_ref"],
        },
        "item_ref": identity["item_ref"],
        "score_change": {
            "item_before": correction["original_item_awarded"],
            "item_after": correction["blind_item_awarded"],
            "delta": correction["total_delta"],
            "total_before": correction["total_before"],
            "total_after": correction["total_after"],
        },
        "pinned_version": slip["pinned_version"],
    }
    exam["score_ledger_events"].append(event)

    # 维护该考试的学员当前总分视图（由账上事件推导，不覆盖原始事件）。
    scores = exam.setdefault("student_current_scores", {})
    current = scores.get(identity["student_id"], {"student_name": identity["student_name"],
                                                  "total": correction["total_before"], "corrections": []})
    current["total"] = correction["total_after"]
    current["corrections"].append({"slip_id": sid, "item_ref": identity["item_ref"],
                                  "delta": correction["total_delta"], "at": event["at"]})
    scores[identity["student_id"]] = current
    write_json(exam_path, exam)

    receipt = {
        "receipt_id": f"REDEEM-{sid}",
        "slip_id": sid,
        "status": "REDEEMED",
        "redeemed_at": utc_now(),
        "redeemer": {"teacher_id": redeemer_teacher_id, "name": redeemer_name},
        "landing": {
            "student_id": identity["student_id"],
            "student_name": identity["student_name"],
            "school_id": identity["school_id"],
            "exam_id": identity["exam_id"],
            "exam_title": exam["title"],
            "item_ref": identity["item_ref"],
            "score": event["score_change"],
        },
        "pinned_version": slip["pinned_version"],
        "exam_ledger_path": str(exam_path),
        "note": "订正已落入该学员本次考试的成绩账本；具名身份仅在本兑现入口解析。",
    }
    case_dir = _case_dir_for_slip(desk, sid)
    if case_dir is not None:
        write_json(case_dir / "redemption-receipt.json", receipt)
    append_jsonl(_redemption_log_path(desk), receipt)
    if ledger is not None:
        ledger.append("slip_redeemed", {"slip_id": sid, "landing": receipt["landing"]},
                      case_id=slip.get("appeal_id"))
    return receipt


def _case_dir_for_slip(desk: Path, slip_id: str) -> Path | None:
    for slip_path in sorted((Path(desk) / "cases").glob("*/slip.json")):
        if read_json(slip_path).get("slip_id") == slip_id:
            return slip_path.parent
    return None
