"""方案一机制：申诉批锁定解释小册、连续匿名件号、外校教师脱网改卷。

包含：

* 由举证证据生成去名复核件（剥离学员/学校/原教师/原分/申诉号）；
* 锁定小册页并由盲改席席位签章（片段哈希入锁，后来同名修正物理上不入包）；
* 向外校教师派发只含其册页/件号的脱网包；
* 改卷记录摄入：指派令牌校验、回避校验、同一匿名件唯一改卷（防重复改分）；
* 中途临时回避：吊销回避教师指派、把未改件重派给备份教师，并核旧件未被重复改分。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .model import append_jsonl, ensure_dir, file_sha256, read_json, utc_now, write_json
from .sealing import SeatSeal

FORBIDDEN_IDENTITY_FIELDS = [
    "student_id", "student_name", "school_id", "exam_id", "original_teacher_id",
    "original_teacher_name", "total_before", "original_awarded", "appeal_id",
]


class DuplicateGradeError(Exception):
    """同一匿名件已有一笔有效改卷。"""


class RecusedGraderError(Exception):
    """改卷教师在摄入时处于有效回避名单。"""


class AssignmentError(Exception):
    """指派令牌/册页/件号不匹配或指派已吊销。"""


def make_anonymous_artifact(spec_art: dict[str, Any], fragment: dict[str, Any]) -> dict[str, Any]:
    """把批次规格中的一件复核材料去名：只留题面、选项、作答、分值与锁定释义/rubric。"""
    return {
        "schema": "blind-seat-anonymous-review-artifact/1",
        "batch_id": spec_art["_batch_id"],
        "anon_no": spec_art["anon_no"],
        "continuous_number": spec_art["anon_no"],
        "page_id": spec_art["page_id"],
        "item_ref": spec_art["item_ref"],
        "points": spec_art["points"],
        "question": spec_art["question"],
        "options": spec_art["options"],
        "student_response": spec_art["student_response"],
        "locked_explanation": {
            "list_id": fragment["list_id"],
            "version": fragment["version"],
            "fragment_id": fragment["fragment_id"],
            "fragment_sha256": fragment["fragment_sha256"],
            "gloss": fragment["gloss"],
            "senses": fragment.get("senses", []),
            "open_to_third_party": True,
        },
        "grading_rubric": {
            "correct_response": spec_art["rubric_correct"],
            "points": spec_art["points"],
            "basis": (
                f"锁定小册 {fragment['fragment_id']}@{fragment['version']} "
                f"（sha256:{fragment['fragment_sha256'][:16]}…）的义项释义；"
                "外校教师按此 rubric 对匿名作答判分"
            ),
        },
        "anonymization": {
            "removed_fields": FORBIDDEN_IDENTITY_FIELDS,
            "rule": "盲改席与外校教师只见连续匿名件号；具名身份由本馆兑现入口单独查回",
        },
    }


def _assignment_token(batch_id: str, page_id: str, teacher_id: str, revision: str = "") -> str:
    suffix = f"-{revision}" if revision else ""
    return f"ASSIGN-{batch_id}-{page_id}-{teacher_id}{suffix}"


def build_batch_workspace(
    desk: Path,
    case_dir: Path,
    spec: dict[str, Any],
    fragments: dict[str, dict[str, Any]],
    seal: SeatSeal,
) -> dict[str, Any]:
    """写出批次工作区：签章锁、册页、匿名件、初始派页表。"""
    case_dir = Path(case_dir)
    batch_dir = ensure_dir(case_dir / "batch")
    art_dir = ensure_dir(batch_dir / "artifacts")
    page_dir = ensure_dir(batch_dir / "pages")
    write_json(batch_dir / "batch-spec.json", spec)

    # 给规格件补上批次 id 并生成匿名件。
    artifacts: dict[str, dict[str, Any]] = {}
    for raw in spec["artifacts"]:
        art_spec = dict(raw)
        art_spec["_batch_id"] = spec["batch_id"]
        fragment = fragments[raw["fragment_id"]]
        artifact = make_anonymous_artifact(art_spec, fragment)
        artifacts[raw["anon_no"]] = artifact
        write_json(art_dir / f"{raw['anon_no']}.json", artifact)

    pages: dict[str, dict[str, Any]] = {}
    for page_id in spec["page_order"]:
        page_spec = spec["pages"][page_id]
        page_fragments = [fragments[fid] for fid in page_spec["fragment_ids"]]
        page_artifacts = [a["anon_no"] for a in spec["artifacts"] if a["page_id"] == page_id]
        page = {
            "page_id": page_id,
            "batch_id": spec["batch_id"],
            "booklet_id": spec["booklet_id"],
            "locked": True,
            "fragments": [
                {k: f[k] for k in ("list_id", "version", "fragment_id", "fragment_sha256", "gloss", "senses")}
                for f in page_fragments
            ],
            "artifact_nos": page_artifacts,
            "issued_to_teacher_id": page_spec["assigned_teacher_id"],
        }
        pages[page_id] = page
        write_json(page_dir / f"{page_id}.json", page)

    anon_sequence = [a["anon_no"] for a in spec["artifacts"]]
    lock_payload = {
        "lock_id": f"LOCK-{spec['booklet_id']}",
        "booklet_id": spec["booklet_id"],
        "batch_id": spec["batch_id"],
        "lock_mode": spec["lock_mode"],
        "locked_at": utc_now(),
        "environment_id": spec["environment_id"],
        "pinned_list_id": spec["pinned_list_id"],
        "pinned_version": spec["pinned_version"],
        "continuous_anon_numbers": anon_sequence,
        "page_order": spec["page_order"],
        "page_fragment_hashes": {
            page_id: [fragments[fid]["fragment_sha256"] for fid in spec["pages"][page_id]["fragment_ids"]]
            for page_id in spec["page_order"]
        },
        "rule": "本锁之后进入改卷视野的只有上述哈希的 1.0.0 释义片段与连续匿名件；任何后来同名修正不得入册",
    }
    lock = seal.sign_payload(lock_payload)
    write_json(batch_dir / "batch-lock.sealed.json", lock)

    assignments = {"batch_id": spec["batch_id"], "updated_at": utc_now(), "assignments": []}
    for page_id in spec["page_order"]:
        page_spec = spec["pages"][page_id]
        anon_nos = [a["anon_no"] for a in spec["artifacts"] if a["page_id"] == page_id]
        token = _assignment_token(spec["batch_id"], page_id, page_spec["assigned_teacher_id"])
        assignments["assignments"].append(
            {
                "assignment_token": token,
                "page_id": page_id,
                "teacher_id": page_spec["assigned_teacher_id"],
                "artifact_nos": anon_nos,
                "status": "ACTIVE",
                "revision": 1,
                "created_at": utc_now(),
            }
        )
    write_json(batch_dir / "assignments.json", assignments)
    ensure_dir(batch_dir / "grades")  # 权威摄入目录（grades.jsonl 由 ingest 追加）

    return {"lock": lock, "artifacts": artifacts, "pages": pages, "assignments": assignments,
            "_batch_dir": str(batch_dir), "_case_dir": str(case_dir)}


def _packet_manifest(packet_dir: Path) -> dict[str, str]:
    files: dict[str, str] = {}
    for path in sorted(packet_dir.rglob("*")):
        if not path.is_file() or path.name == "MANIFEST.json" or "__pycache__" in path.parts:
            continue
        files[path.relative_to(packet_dir).as_posix()] = file_sha256(path)
    manifest = {"packet": packet_dir.name, "file_count": len(files), "files": files}
    write_json(packet_dir / "MANIFEST.json", manifest)
    return manifest


def create_external_packets(desk: Path, spec: dict[str, Any], workspace: dict[str, Any]) -> list[Path]:
    """为每个初始派页教师生成脱网包（只含其册页与匿名件）。"""
    packets_root = Path(desk) / "external-packets" / spec["batch_id"]
    ensure_dir(packets_root)
    lock_doc = read_json(Path(workspace["_batch_dir"]) / "batch-lock.sealed.json") if "_batch_dir" in workspace else None
    if lock_doc is None:
        raise ValueError("workspace must carry _batch_dir and lock")

    teacher_pages: dict[str, list[str]] = {}
    teacher_anons: dict[str, list[str]] = {}
    for assignment in workspace["assignments"]["assignments"]:
        if assignment["status"] != "ACTIVE":
            continue
        tid = assignment["teacher_id"]
        teacher_pages.setdefault(tid, []).append(assignment["page_id"])
        teacher_anons.setdefault(tid, []).extend(assignment["artifact_nos"])

    readme = (
        "# 外校教师脱网改卷包（虚构演练）\n\n"
        "1. 本包只含本批**锁定版本**解释小册页与连续匿名件号；请离线完成判分，不要联网检索释义。\n"
        "2. 只能依据 `booklet-lock.sealed.json` 锁定的释义片段与 `grading_rubric` 判分；"
        "即使你知道有更新的同名释义，也不得用于本批。\n"
        "3. 件中没有学员姓名、学校、考试与原分数；不要尝试反查身份。\n"
        "4. 把每件判分写入 `filled-grades/<匿名件号>.grade.json`，并填 `grading-sheet.filled.json`；"
        "恢复线路后由馆方同步渠道交件，每件仅一笔。\n"
    )

    packet_paths: list[Path] = []
    for teacher_id, page_ids in teacher_pages.items():
        packet = ensure_dir(packets_root / teacher_id)
        (packet / "pages").mkdir(exist_ok=True)
        (packet / "artifacts").mkdir(exist_ok=True)
        (packet / "filled-grades").mkdir(exist_ok=True)
        (packet / "README.md").write_text(readme, encoding="utf-8")
        write_json(packet / "booklet-lock.sealed.json", lock_doc)
        for page_id in page_ids:
            write_json(packet / "pages" / f"{page_id}.json", workspace["pages"][page_id])
        for anon_no in teacher_anons.get(teacher_id, []):
            write_json(packet / "artifacts" / f"{anon_no}.json", workspace["artifacts"][anon_no])
        template = {
            "batch_id": spec["batch_id"],
            "teacher_id": teacher_id,
            "grading_sheet": [
                {"anon_no": anon_no, "awarded": None, "verdict": None, "note": "脱网判分后填写"}
                for anon_no in teacher_anons.get(teacher_id, [])
            ],
        }
        write_json(packet / "grading-sheet.template.json", template)
        _packet_manifest(packet)
        packet_paths.append(packet)
    return packet_paths


def simulate_teacher_grade(spec_art: dict[str, Any], artifact: dict[str, Any], teacher_id: str,
                            assignment_token: str) -> dict[str, Any]:
    """模拟外校教师按锁定 rubric 完成一笔脱网改卷，生成结构化判分记录。"""
    correct = artifact["grading_rubric"]["correct_response"]
    response = artifact["student_response"]
    is_correct = response == correct
    awarded = artifact["points"] if is_correct else 0
    return {
        "grade_id": f"GRADE-{spec_art['_batch_id']}-{spec_art['anon_no']}",
        "batch_id": spec_art["_batch_id"],
        "anon_no": spec_art["anon_no"],
        "teacher_id": teacher_id,
        "assignment_token": assignment_token,
        "student_response": response,
        "rubric_correct_response": correct,
        "teacher_awarded": awarded,
        "expected_awarded": awarded,
        "verdict": "student_answer_matches_pinned_rubric" if is_correct else "student_answer_differs_from_pinned_rubric",
        "note": (
            f"按锁定片段 {artifact['locked_explanation']['fragment_id']}@"
            f"{artifact['locked_explanation']['version']} 的 rubric：作答 {response} 对正确项 {correct}，"
            f"给 {awarded}/{artifact['points']} 分"
        ),
        "graded_offline": True,
        "graded_at": utc_now(),
    }


def write_filled_grade(packet_dir: Path, grade: dict[str, Any]) -> Path:
    path = Path(packet_dir) / "filled-grades" / f"{grade['anon_no']}.grade.json"
    write_json(path, grade)
    return path


def load_recusal_entries(state_dir: Path | str) -> list[dict[str, Any]]:
    path = Path(state_dir) / "recusal-list.json"
    if not path.exists():
        return []
    return read_json(path).get("entries", [])


def teacher_recused(state_dir: Path | str, teacher_id: str, *, batch_id: str | None = None,
                    session_id: str | None = None) -> dict[str, Any] | None:
    for entry in load_recusal_entries(state_dir):
        if entry.get("teacher_id") != teacher_id or entry.get("status") != "ACTIVE":
            continue
        scope = entry.get("scope", "all")
        if scope == "all":
            return entry
        if scope == f"batch:{batch_id}" and batch_id:
            return entry
        if scope == f"session:{session_id}" and session_id:
            return entry
    return None


def _load_assignments(batch_dir: Path) -> dict[str, Any]:
    return read_json(batch_dir / "assignments.json")


def ingest_grade(case_dir: Path | str, grade: dict[str, Any], *, state_dir: Path | str | None = None) -> dict[str, Any]:
    """权威摄入一笔改卷；任何校验失败都抛异常或返回拒绝（HTTP 层映射状态码）。"""
    case_dir = Path(case_dir)
    batch_dir = case_dir / "batch"
    spec = read_json(batch_dir / "batch-spec.json")
    anon_no = grade["anon_no"]
    spec_art = next((a for a in spec["artifacts"] if a["anon_no"] == anon_no), None)
    if spec_art is None:
        raise AssignmentError(f"unknown anon_no {anon_no} in batch {spec['batch_id']}")

    assignments = _load_assignments(batch_dir)
    token = grade.get("assignment_token")
    assignment = next(
        (a for a in assignments["assignments"] if a["assignment_token"] == token), None
    )
    if assignment is None:
        raise AssignmentError(f"unknown assignment token {token}")
    if assignment["status"] != "ACTIVE":
        raise AssignmentError(
            f"assignment {token} for teacher {assignment['teacher_id']} is {assignment['status']}（回避/重派后旧令牌作废）"
        )
    if assignment["teacher_id"] != grade.get("teacher_id"):
        raise AssignmentError("grade teacher does not match assignment teacher")
    if anon_no not in assignment["artifact_nos"]:
        raise AssignmentError(f"anon {anon_no} not covered by assignment {token}")

    if state_dir is not None:
        recusal = teacher_recused(
            state_dir, grade["teacher_id"], batch_id=spec["batch_id"],
            session_id=grade.get("session_id"),
        )
        if recusal is not None:
            raise RecusedGraderError(
                f"teacher {grade['teacher_id']} under active recusal {recusal.get('recusal_id')}: {recusal.get('reason')}"
            )

    grades_path = batch_dir / "grades.jsonl"
    existing = read_jsonl_safe(grades_path)
    for row in existing:
        if row["anon_no"] == anon_no:
            raise DuplicateGradeError(f"anon {anon_no} already graded by {row.get('teacher_id')} (grade {row.get('grade_id')})")
        if row.get("grade_id") == grade.get("grade_id"):
            raise DuplicateGradeError(f"grade_id {grade.get('grade_id')} already ingested")

    row = dict(grade)
    row.update({
        "ingested_at": utc_now(),
        "intake_seq": len(existing) + 1,
        "recusal_status_at_intake": "ACTIVE",
        "batch_id": spec["batch_id"],
    })
    append_jsonl(grades_path, row)
    return row


def read_jsonl_safe(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def declare_recusal_and_transfer(
    desk: Path,
    case_dir: Path | str,
    spec: dict[str, Any],
    *,
    state_dir: Path | str,
    teacher_id: str,
    reason: str,
    replacement_teacher_id: str,
    effective_at: str,
) -> dict[str, Any]:
    """登记临时回避，吊销该教师在册页指派，并把未改件重派给备份教师；旧件保留不重改。"""
    desk = Path(desk)
    state_dir = Path(state_dir)
    list_path = state_dir / "recusal-list.json"
    recusal_list = read_json(list_path)
    recusal_id = f"RECUSE-{spec['batch_id']}-{teacher_id}"
    entry = {
        "recusal_id": recusal_id,
        "teacher_id": teacher_id,
        "effective_at": effective_at,
        "declared_at": utc_now(),
        "reason": reason,
        "relation": "当天参与同一笔基础编写（BOOKLET-BASE-20261203）的释义条编写",
        "scope": f"batch:{spec['batch_id']}",
        "status": "ACTIVE",
    }
    recusal_list["entries"].append(entry)
    recusal_list["updated_at"] = utc_now()
    write_json(list_path, recusal_list)

    batch_dir = Path(case_dir) / "batch"
    assignments_doc = read_json(batch_dir / "assignments.json")
    grades = read_jsonl_safe(batch_dir / "grades.jsonl")
    graded_anons = {g["anon_no"] for g in grades}

    transferred: list[str] = []
    retained_old: list[dict[str, str]] = []
    new_assignments: list[dict[str, Any]] = []
    for assignment in assignments_doc["assignments"]:
        if assignment["teacher_id"] != teacher_id or assignment["status"] != "ACTIVE":
            continue
        assignment["status"] = "RECUSED_REVOKED"
        assignment["revoked_at"] = utc_now()
        ungraded = [a for a in assignment["artifact_nos"] if a not in graded_anons]
        already = [a for a in assignment["artifact_nos"] if a in graded_anons]
        for anon in already:
            grade_row = next(g for g in grades if g["anon_no"] == anon)
            retained_old.append({"anon_no": anon, "grade_id": grade_row["grade_id"],
                                  "grader": teacher_id, "note": "回避前已完成的旧件，保留唯一改分记录，不重复改分，转审计复核"})
        if ungraded:
            new_token = _assignment_token(spec["batch_id"], assignment["page_id"], replacement_teacher_id, revision="R2")
            new_assignment = {
                "assignment_token": new_token,
                "page_id": assignment["page_id"],
                "teacher_id": replacement_teacher_id,
                "artifact_nos": ungraded,
                "status": "ACTIVE",
                "revision": 2,
                "transferred_from_token": assignment["assignment_token"],
                "transferred_from_teacher": teacher_id,
                "created_at": utc_now(),
            }
            assignments_doc["assignments"].append(new_assignment)
            new_assignments.append(new_assignment)
            transferred.extend(ungraded)
            assignment["replaced_by_token"] = new_token

    assignments_doc["updated_at"] = utc_now()
    write_json(batch_dir / "assignments.json", assignments_doc)

    transfer_record = {
        "transfer_id": f"TRANSFER-{spec['batch_id']}-{teacher_id}->{replacement_teacher_id}",
        "at": utc_now(),
        "recusal_id": recusal_id,
        "batch_id": spec["batch_id"],
        "recused_teacher": teacher_id,
        "replacement_teacher": replacement_teacher_id,
        "transferred_artifact_nos": transferred,
        "already_graded_old_artifacts_retained_not_regraded": retained_old,
        "new_assignment_tokens": [a["assignment_token"] for a in new_assignments],
        "dedup_rule": "每个匿名件在 grades.jsonl 中至多一笔；重派只覆盖未改件",
    }
    append_jsonl(batch_dir / "transfers.jsonl", transfer_record)
    return transfer_record


def audit_batch(case_dir: Path | str, spec: dict[str, Any]) -> dict[str, Any]:
    """批次防重复改分与版本一致性审计。"""
    batch_dir = Path(case_dir) / "batch"
    grades = read_jsonl_safe(batch_dir / "grades.jsonl")
    assignments_doc = read_json(batch_dir / "assignments.json")
    transfers = read_jsonl_safe(batch_dir / "transfers.jsonl")

    expected_anons = [a["anon_no"] for a in spec["artifacts"]]
    grade_by_anon: dict[str, list[dict[str, Any]]] = {}
    for row in grades:
        grade_by_anon.setdefault(row["anon_no"], []).append(row)

    duplicate_anons = {anon: len(rows) for anon, rows in grade_by_anon.items() if len(rows) > 1}
    missing = [anon for anon in expected_anons if anon not in grade_by_anon]
    extra = [anon for anon in grade_by_anon if anon not in expected_anons]

    rubric_mismatches: list[dict[str, Any]] = []
    for spec_art in spec["artifacts"]:
        rows = grade_by_anon.get(spec_art["anon_no"], [])
        for row in rows:
            expected = spec_art["points"] if spec_art["student_response"] == spec_art["rubric_correct"] else 0
            if row.get("teacher_awarded") != expected or row.get("expected_awarded") != expected:
                rubric_mismatches.append({"anon_no": spec_art["anon_no"], "expected": expected,
                                          "teacher_awarded": row.get("teacher_awarded")})

    grader_map = {anon: rows[0]["teacher_id"] for anon, rows in grade_by_anon.items() if len(rows) == 1}
    token_map = {a["assignment_token"]: a for a in assignments_doc["assignments"]}
    token_problems: list[str] = []
    for row in grades:
        assignment = token_map.get(row["assignment_token"])
        if assignment is None:
            token_problems.append(f"{row['anon_no']}: unknown token")
        elif assignment["teacher_id"] != row["teacher_id"]:
            token_problems.append(f"{row['anon_no']}: teacher/token mismatch")

    recusal_audit = []
    for transfer in transfers:
        for old in transfer["already_graded_old_artifacts_retained_not_regraded"]:
            anon = old["anon_no"]
            rows = grade_by_anon.get(anon, [])
            recusal_audit.append({
                "anon_no": anon,
                "recused_teacher_grade_rows": [r["grade_id"] for r in rows if r["teacher_id"] == transfer["recused_teacher"]],
                "other_teacher_grade_rows": [r["grade_id"] for r in rows if r["teacher_id"] != transfer["recused_teacher"]],
                "not_regraded": len(rows) == 1 and rows[0]["teacher_id"] == transfer["recused_teacher"],
            })

    ok = (
        len(grades) == len(expected_anons)
        and not duplicate_anons
        and not missing
        and not extra
        and not rubric_mismatches
        and not token_problems
        and all(item["not_regraded"] for item in recusal_audit)
    )
    return {
        "ok": ok,
        "batch_id": spec["batch_id"],
        "expected_artifacts": len(expected_anons),
        "grade_rows": len(grades),
        "distinct_graded_anons": len(grade_by_anon),
        "duplicate_anons": duplicate_anons,
        "missing_anons": missing,
        "extra_anons": extra,
        "rubric_mismatches": rubric_mismatches,
        "token_problems": token_problems,
        "grader_by_anon": grader_map,
        "recusal_reassignment_audit": recusal_audit,
        "transfers": transfers,
    }
