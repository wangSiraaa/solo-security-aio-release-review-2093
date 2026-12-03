"""演练总编排：同一合法申诉 + 临时回避 + 短时断联，跑完规定的四个场景。

场景顺序（严格对应任务验收）：

* S1 ``S1-LEGAL-CLEAN``：同版证据完备、教师无回避 → 方案一批次真实改卷 →
  真订正签发并经本馆兑现入口落到林知夏的 EXAM-...20261128-P2（78→82）；
  同批注入 EXT-T-102 临时回避，验证册页重派与旧件不重复改分；
  用真实 loopback HTTP 做短时断联 + 发件箱幂等重投。
* S2 ``S2-ENV-SWAP``：只把考试环境换成不含当时释义的另一已装包 B、
  不给历史认定材料 → 证据 UNRESOLVED，禁止借现值改原分，不发联、不动账。
* S3 ``S3-RECUSAL-GATE``：恢复原考试来源，只加入唯一可用教师 EXT-T-101
  当次回避 → 闸门拦截，不得发订正。
* S4 ``S4-STRANGER-ENTRY``：陌生考题（2018 酝酿）+ 不同学员苏晚的入口 →
  第二次真订正，落到 EXAM-...20261130-P1（85→89）。
"""
from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any

from . import world
from .booklet import (
    audit_batch,
    build_batch_workspace,
    create_external_packets,
    declare_recusal_and_transfer,
    ingest_grade,
    read_jsonl_safe,
    simulate_teacher_grade,
    write_filled_grade,
    _packet_manifest,
)
from .evidence import (
    all_pinned_fragments,
    load_crosscheck,
    restore_evidence,
)
from .ledger import AppealLedger
from .model import (
    DEFAULT_DESK,
    T_EXAM_A,
    T_EXAM_B,
    T_RECUSAL,
    ensure_dir,
    read_json,
    utc_now,
    write_json,
)
from .seat import GateError, SeatGate, compute_correction, issue_correction_slip
from .sealing import SeatSeal
from .sync import HttpSyncClient, NetworkUnavailable, Outbox, SyncContext, start_server, stop_server
from .vault import redeem
from .visibility import audit_all_packets, write_external_view_sample

BATCH_A = "BATCH-20261203-A"
BATCH_B = "BATCH-20261203-B"
SLIP_SEQ_007 = 1
SLIP_SEQ_014 = 2


class Assertions:
    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []

    def check(self, name: str, condition: bool, detail: Any = None) -> bool:
        self.items.append({"name": name, "passed": bool(condition), "detail": detail})
        return bool(condition)

    @property
    def ok(self) -> bool:
        return all(item["passed"] for item in self.items)


def reset_runtime(desk: Path) -> None:
    """清除上一次演练的运行产物；保留 fixtures 与席位密钥。"""
    for name in ("cases", "external-packets", "exports", "reports", "disconnect", "vault"):
        path = Path(desk) / name
        if path.exists():
            shutil.rmtree(path)
    for name in ("ledger.jsonl",):
        path = Path(desk) / name
        if path.exists():
            path.unlink()
    world.init_seat_state(desk)
    world.init_live_exams(desk)


def _case_dir(desk: Path, name: str) -> Path:
    return ensure_dir(Path(desk) / "cases" / name)


def _token_by_anon(workspace: dict[str, Any]) -> dict[str, tuple[str, str]]:
    """anon -> (assignment_token, teacher_id)，取初始 ACTIVE 派页。"""
    out: dict[str, tuple[str, str]] = {}
    for assignment in workspace["assignments"]["assignments"]:
        if assignment["status"] != "ACTIVE":
            continue
        for anon in assignment["artifact_nos"]:
            out[anon] = (assignment["assignment_token"], assignment["teacher_id"])
    return out


def _write_grade_sheets(desk: Path, spec: dict[str, Any], workspace: dict[str, Any],
                        token_map: dict[str, tuple[str, str]]) -> dict[str, dict[str, Any]]:
    grades: dict[str, dict[str, Any]] = {}
    packet_root = Path(desk) / "external-packets" / spec["batch_id"]
    for raw in spec["artifacts"]:
        spec_art = dict(raw, _batch_id=spec["batch_id"])
        token, teacher = token_map[raw["anon_no"]]
        grade = simulate_teacher_grade(spec_art, workspace["artifacts"][raw["anon_no"]], teacher, token)
        grades[raw["anon_no"]] = grade
        packet_dir = packet_root / teacher
        write_filled_grade(packet_dir, grade)
    return grades


def _regenerate_packet_manifests(desk: Path, batch_id: str) -> None:
    root = Path(desk) / "external-packets" / batch_id
    if root.exists():
        for packet in sorted(p for p in root.iterdir() if p.is_dir()):
            _packet_manifest(packet)


def _vault_case_key(vault: dict[str, Any], batch_id: str, anon_no: str) -> str:
    for key, entry in vault["case_keys"].items():
        if entry["batch_id"] == batch_id and entry["anon_no"] == anon_no:
            return key
    raise KeyError(f"no vault key for {batch_id}/{anon_no}")


def run_all(desk: Path | str = DEFAULT_DESK) -> dict[str, Any]:
    desk = Path(desk)
    if not (desk / "fixtures" / "environments").exists():
        world.bootstrap_desk(desk)
    reset_runtime(desk)

    assertions = Assertions()
    ledger = AppealLedger(desk)
    seal = SeatSeal(desk)
    seal.ensure_keypair()
    vault = read_json(desk / "fixtures" / "vault" / "identity-vault.json")
    xc = load_crosscheck(desk)
    ledger.append("drill_start", {"desk": str(desk), "mode_chosen": "A_LOCKED_BOOKLET_OFFLINE_EXTERNAL_GRADERS"})

    report: dict[str, Any] = {
        "drill_id": "APPEAL-BLIND-SEAT-DRILL-20261203",
        "generated_at": utc_now(),
        "chosen_mode": {
            "option": "A",
            "name": "申诉批临时锁定解释小册 + 预贴连续匿名件号 + 外校教师脱网改卷",
            "why": [
                "版本哈希入锁，后来的同名修正 1.1.0 物理上无法进入外校改卷视野，直接落实‘不能拿后来的解释改判’；",
                "脱网包 + 连续匿名件号使外校教师可在断联时照常改卷，短时断联只影响交件同步，不阻塞改卷；",
                "派页/指派令牌与唯一改卷账本使中途临时回避可精确重派未改册页并审计旧件不被重复改分；",
                "盲改席只消费去名件；具名身份与成绩落账集中在本馆兑现入口，职责分离可验证。",
            ],
            "contrast_option_b": "每次请求在线取现行抽取与件号：到岗变化灵活、不预先占用未签到人课时；但线路中断时本月底最后一份急申诉的抽取与改卷都要等待（见 disconnect.mode_b_contrast_probe）。",
        },
        "headline_answer": (
            "盲改席应看到的是举证席从该次考试‘实际装包’还原并哈希锁定的考试当时释义版本："
            "本案为 school-appeal-gloss-2026Q4@1.0.0 中旧词号 2013‘讲究’的 FRAG-G2013-V100；"
            "它以去名匿名件 + 锁定小册页到达盲改席/外校教师。不是提交时的在线现行版，"
            "也不是维护分支 maint/gloss-2013-same-name-fix 的同名修正 1.1.0。"
        ),
        "scenarios": {},
        "assertions": assertions.items,
    }

    # ================================================================ S1
    s1_dir = _case_dir(desk, "S1-LEGAL-CLEAN")
    spec_a = read_json(desk / "fixtures" / "batch-specs" / f"{BATCH_A}.json")
    appeal_007 = read_json(desk / "fixtures" / "appeal-forms" / "APPEAL-2026-1203-007.json")

    ev13 = restore_evidence(desk, environment=world.ENV_A_ID, word="2013",
                           exam_held_at=T_EXAM_A, crosscheck=xc, case_id="S1-LEGAL-CLEAN")
    write_json(s1_dir / "evidence-pack-2013.json", ev13)
    assertions.check("S1 证据完备：2013 锁定为考试当时 1.0.0/FRAG-G2013-V100",
                     ev13["status"] == "EVIDENCE_COMPLETE_SAME_VERSION"
                     and ev13["pinned_fragment"]["version"] == "1.0.0"
                     and ev13["pinned_fragment"]["fragment_id"] == "FRAG-G2013-V100"
                     and ev13["crosscheck"]["matching_fragment_in_package"]
                     and ev13["crosscheck"]["entrypoint_signature_verified"],
                     {"status": ev13["status"], "pinned": ev13.get("pinned_fragment") and {
                         "version": ev13["pinned_fragment"]["version"],
                         "fragment_id": ev13["pinned_fragment"]["fragment_id"],
                         "sha256": ev13["pinned_fragment"]["fragment_sha256"][:20]},
                         "crosscheck": ev13["crosscheck"]})
    ledger.append("evidence_restored", {"case": "S1", "word": "2013", "status": ev13["status"],
                                        "fragment_sha256": ev13["pinned_fragment"]["fragment_sha256"]})

    fragments = all_pinned_fragments(desk, world.ENV_A_ID)
    assertions.check("装包 A 含全部 5 个可开放 1.0.0 片段", len(fragments) == 5, sorted(fragments))

    workspace_a = build_batch_workspace(desk, s1_dir, spec_a, fragments, seal)
    packets_a = create_external_packets(desk, spec_a, workspace_a)
    write_external_view_sample(desk, BATCH_A, "ANON-0003", workspace_a["artifacts"]["ANON-0003"])
    ledger.append("booklet_locked", {"batch": BATCH_A, "booklet": spec_a["booklet_id"],
                                      "anon_count": len(spec_a["artifacts"]), "packets": len(packets_a)})

    token_map_a = _token_by_anon(workspace_a)
    grades_a = _write_grade_sheets(desk, spec_a, workspace_a, token_map_a)

    # ---- 真实 loopback 同步渠道 + 脚本化断联/回避时序 ----
    extract_index = {f["legacy_id"]: {"word": f["legacy_id"], "list_id": f["list_id"],
                                      "version": f["version"], "fragment_id": f["fragment_id"],
                                      "fragment_sha256": f["fragment_sha256"]}
                     for f in fragments.values()}
    ctx = SyncContext(desk, s1_dir, desk / "seat-state", extract_index)
    server, base_url = start_server(ctx)
    client = HttpSyncClient(base_url)
    sync_log: list[dict[str, Any]] = []
    try:
        health = client.health()
        sync_log.append({"step": "health", "response": health})

        # 1) 断联/回避前：ANON-0001..0005 正常交件（含 T-102 回避前已改的 ANON-0005）。
        pre_recusal = ["ANON-0001", "ANON-0002", "ANON-0003", "ANON-0004", "ANON-0005"]
        for anon in pre_recusal:
            resp = client.submit_grade(grades_a[anon])
            sync_log.append({"step": f"submit_pre_recusal_{anon}", "grade_teacher": grades_a[anon]["teacher_id"],
                             "response": resp})
            assertions.check(f"交件成功 {anon}", resp.get("ok") is True and not resp.get("duplicate"), resp)

        # 2) 临时回避生效：T-102 当天参与同一笔基础编写。
        transfer = declare_recusal_and_transfer(
            desk, s1_dir, spec_a, state_dir=desk / "seat-state",
            teacher_id="EXT-T-102",
            reason="2026-12-03 当天参与同一笔基础编写 BOOKLET-BASE-20261203（FRAG-G2015-V100 眉目条），突然被判回避",
            replacement_teacher_id="EXT-T-103", effective_at=T_RECUSAL)
        write_json(s1_dir / "recusal-drill.json",
                   {"declared_at": utc_now(), "event": "TEMPORARY_RECUSAL_EXT-T-102", "transfer": transfer})
        ledger.append("recusal_declared", {"teacher": "EXT-T-102", "batch": BATCH_A,
                                           "transferred": transfer["transferred_artifact_nos"],
                                           "retained_old": transfer["already_graded_old_artifacts_retained_not_regraded"]})

        # 3) 回避后 T-102 旧令牌补交 ANON-0006 → 必须被拒（令牌已吊销/回避）。
        rejected_late = client.submit_grade(grades_a["ANON-0006"])
        sync_log.append({"step": "negative_probe_t102_late_0006", "response": rejected_late})
        assertions.check("回避教师旧令牌补交被拒（403 ASSIGNMENT_INVALID/RECUSED）",
                         rejected_late.get("ok") is False
                         and rejected_late.get("error_code") in {"ASSIGNMENT_INVALID", "GRADER_RECUSED"},
                         rejected_late)

        # 4) 重复交同一 ANON-0003 → 幂等去重，不产生第二笔。
        dup_resp = client.submit_grade(grades_a["ANON-0003"])
        sync_log.append({"step": "duplicate_probe_0003", "response": dup_resp})
        assertions.check("同一匿名件重复交件被幂等去重", dup_resp.get("duplicate") is True, dup_resp)

        # 5) 重派给 T-103 的 ANON-0006 用新 R2 令牌交件。
        new_token_0006 = transfer["new_assignment_tokens"][0]
        grade_0006_r2 = dict(grades_a["ANON-0006"])
        grade_0006_r2["teacher_id"] = "EXT-T-103"
        grade_0006_r2["assignment_token"] = new_token_0006
        grade_0006_r2["note"] = "回避重派后由备份教师 EXT-T-103 按同一锁定 rubric 改判（唯一有效改卷）"
        write_filled_grade(desk / "external-packets" / BATCH_A / "EXT-T-103", grade_0006_r2)
        # 给替换教师补派册页与件，并写移交附页。
        t103_packet = desk / "external-packets" / BATCH_A / "EXT-T-103"
        r2_page = dict(workspace_a["pages"]["PAGE-03"])
        r2_page["page_id"] = "PAGE-03-R2"
        r2_page["revision"] = 2
        r2_page["issued_to_teacher_id"] = "EXT-T-103"
        r2_page["transferred_from_teacher"] = "EXT-T-102"
        write_json(t103_packet / "pages" / "PAGE-03-R2.json", r2_page)
        write_json(t103_packet / "artifacts" / "ANON-0006.json", workspace_a["artifacts"]["ANON-0006"])
        (t103_packet / "TRANSFER-ADDENDUM.md").write_text(
            "# 册页重派附页\n\nPAGE-03 原指派 EXT-T-102 于 2026-12-03 临时回避；"
            "ANON-0005 为其回避前已改旧件，保留原记录不重复改分；"
            "ANON-0006 重派给 EXT-T-103，使用新令牌 `%s`。\n" % new_token_0006, encoding="utf-8")
        resp_0006 = client.submit_grade(grade_0006_r2)
        sync_log.append({"step": "submit_transferred_0006_by_t103", "response": resp_0006})
        assertions.check("重派件 ANON-0006 由 T-103 新令牌成功摄入",
                         resp_0006.get("ok") is True and not resp_0006.get("duplicate"), resp_0006)

        # 6) 短时断联：停服（真实连接中断），月底急件 ANON-0008 等在发件箱。
        port = int(base_url.rsplit(":", 1)[-1])
        stop_server(server)
        cut_at = utc_now()
        disc: dict[str, Any] = {"cut_at": cut_at, "port": port, "probes": {}}
        try:
            client.health()
            disc["probes"]["health"] = "UNEXPECTED_OK"
        except NetworkUnavailable as exc:
            disc["probes"]["health"] = f"NETWORK_UNAVAILABLE: {exc}"
        try:
            client.fetch_extract("2013")
            disc["probes"]["mode_b_online_extract"] = "UNEXPECTED_OK"
        except NetworkUnavailable as exc:
            disc["probes"]["mode_b_online_extract"] = f"NETWORK_UNAVAILABLE: {exc}"
        try:
            client.submit_grade(grades_a["ANON-0007"])
            disc["probes"]["submit_0007"] = "UNEXPECTED_OK"
        except NetworkUnavailable as exc:
            disc["probes"]["submit_0007"] = f"NETWORK_UNAVAILABLE: {exc}"

        outbox = Outbox(s1_dir / "disconnect-outbox.jsonl")
        outbox.add(grades_a["ANON-0007"])
        outbox.add(grades_a["ANON-0008"])  # urgent_month_end=True 的最后一份急申诉件
        events_down: list[dict[str, Any]] = []
        t0 = time.monotonic()
        flush_down = outbox.flush(client, on_event=lambda kind, ev: events_down.append({"phase": "down", "event": kind, **ev}))
        time.sleep(0.35)  # 一次短时断联演练窗口
        disc["outage_seconds_approx"] = round(time.monotonic() - t0, 3)
        disc["outbox_flush_while_down"] = flush_down
        disc["events_while_down"] = events_down
        assertions.check("断联期间交件/在线抽取均不可用且发件箱排队",
                         flush_down["network_down"] and flush_down["pending"] == ["GRADE-BATCH-20261203-A-ANON-0007"]
                         and "NETWORK_UNAVAILABLE" in disc["probes"]["mode_b_online_extract"], disc)

        # 7) 线路恢复（同端口重启服务），发件箱幂等重投成功。
        server2, base_url2 = start_server(ctx, port=port)
        client2 = HttpSyncClient(base_url2)
        restored_at = utc_now()
        events_up: list[dict[str, Any]] = []
        flush_up = outbox.flush(client2, on_event=lambda kind, ev: events_up.append({"phase": "up", "event": kind, **ev}))
        disc.update({"restored_at": restored_at, "outbox_flush_after_restore": flush_up,
                     "events_after_restore": events_up,
                     "queued_urgent_last": "ANON-0008（urgent_month_end，脱网期间已完成改卷，仅同步等待）",
                     "mode_b_contrast_probe": {
                         "scheme": "B 每次请求在线取得现行抽取结果和匿名件号",
                         "during_outage": "在线抽取 /extract/2013 连接被拒",
                         "consequence": "本月底最后一份急申诉在方案二下必须等线路可用才能取版本/件号并改卷；方案一锁册已在本地，改卷未中断",
                     }})
        write_json(s1_dir / "sync-and-disconnect.json", {"sync_log": sync_log, "disconnect": disc})
        write_json(s1_dir / "disconnect-drill.json", disc)
        assertions.check("恢复后发件箱全部投递且无重复",
                         set(flush_up["delivered"]) == {"GRADE-BATCH-20261203-A-ANON-0007",
                                                        "GRADE-BATCH-20261203-A-ANON-0008"}
                         and not flush_up["rejected"], flush_up)
        stop_server(server2)
    finally:
        try:
            stop_server(server)
        except Exception:
            pass

    _regenerate_packet_manifests(desk, BATCH_A)
    audit_a = audit_batch(s1_dir, spec_a)
    write_json(s1_dir / "batch-audit.json", audit_a)
    assertions.check("批次 A 审计：8 件各一笔、无重复、rubric 全一致、旧件未被重改",
                     audit_a["ok"], {k: audit_a[k] for k in
                                     ("grade_rows", "duplicate_anons", "missing_anons", "rubric_mismatches",
                                      "token_problems", "recusal_reassignment_audit")})
    ledger.append("batch_grading_complete", {"batch": BATCH_A, "grades": audit_a["grade_rows"],
                                            "audit_ok": audit_a["ok"]})

    # 课时：批次 A 完成 8 份复核件，消耗 8 个课时份（闸门先验余额）。
    gate_main = SeatGate(desk)
    quota_pre = gate_main.check_quota(len(spec_a["artifacts"]))
    quota_consume_a = gate_main.consume_quota(case_id="S1-LEGAL-CLEAN", anon_no=BATCH_A,
                                              grade_id=f"BATCH-GRADES-{BATCH_A}", units=len(spec_a["artifacts"]))
    assertions.check("课时闸门：批次 A 8 份复核消耗后余额正确（20→12）",
                     quota_pre["remaining_before"] == 20 and quota_consume_a["consumed_units"] == 8,
                     quota_consume_a)

    # ---- S1 订正处理：仅 ANON-0003 有分数差 → 闸门 + 签发 + 兑现落账 ----
    grades_a_rows = {g["anon_no"]: g for g in read_jsonl_safe(s1_dir / "batch" / "grades.jsonl")}
    processing_a: list[dict[str, Any]] = []
    s1_landing = None
    for spec_art in spec_a["artifacts"]:
        anon = spec_art["anon_no"]
        key = _vault_case_key(vault, BATCH_A, anon)
        ident = vault["case_keys"][key]
        row = grades_a_rows[anon]
        corr = compute_correction(teacher_awarded=row["teacher_awarded"],
                                  original_awarded=ident["original_awarded"],
                                  points=spec_art["points"], total_before=ident["total_before"])
        processing_a.append({"anon_no": anon, "case_key": key, "correction": corr,
                            "grader": row["teacher_id"], "appeal_id": ident.get("appeal_id")})
        if corr["has_correction"] and ident.get("appeal_id") == "APPEAL-2026-1203-007":
            gate_main.check_appeal_permission(ident["student_id"], ident["exam_id"])
            gate_main.check_grader_recusal(row["teacher_id"], batch_id=BATCH_A)
            pinned_0003 = fragments[spec_art["fragment_id"]]
            slip = issue_correction_slip(
                desk, s1_dir, appeal_id=appeal_007["appeal_id"], batch_id=BATCH_A, anon_no=anon,
                case_key=key, correction=corr, pinned=pinned_0003, grade_row=row,
                slip_seq=SLIP_SEQ_007, ledger=ledger)
            sig_ok = seal.verify(slip)["ok"]
            assertions.check("S1 订正联签章有效", sig_ok, slip["slip_id"])
            receipt = redeem(desk, slip=slip, redeemer_teacher_id="T-XG-01",
                             redeemer_name="周砚秋", ledger=ledger)
            s1_landing = receipt["landing"]
            assertions.check("S1 真订正落到林知夏 STU-XG-3017 的 EXAM-...20261128-P2，78→82",
                             s1_landing["student_name"] == "林知夏"
                             and s1_landing["student_id"] == "STU-XG-3017"
                             and s1_landing["exam_id"] == "EXAM-XG-C3-YW-20261128-P2"
                             and s1_landing["score"]["total_before"] == 78
                             and s1_landing["score"]["total_after"] == 82
                             and s1_landing["score"]["delta"] == 4, s1_landing)
            # 重复兑现必须被拒。
            try:
                redeem(desk, slip=slip, redeemer_teacher_id="T-XG-01", ledger=ledger)
                assertions.check("S1 订正联重复兑现被拒", False, "second redeem succeeded")
            except Exception as exc:
                assertions.check("S1 订正联重复兑现被拒", getattr(exc, "code", "") == "SLIP_ALREADY_REDEEMED",
                                 getattr(exc, "code", str(exc)))
    write_json(s1_dir / "processing.json", {"corrections": processing_a, "quota_after_batch_a": gate_main.snapshot()})
    report["scenarios"]["S1_LEGAL_CLEAN"] = {
        "title": "同版证据完备且教师无回避 → 真订正",
        "status": "CORRECTION_ISSUED_AND_REDEEMED",
        "appeal_id": appeal_007["appeal_id"],
        "evidence_status": ev13["status"],
        "pinned_version": {"list_id": ev13["pinned_fragment"]["list_id"],
                           "version": ev13["pinned_fragment"]["version"],
                           "fragment_id": ev13["pinned_fragment"]["fragment_id"],
                           "fragment_sha256": ev13["pinned_fragment"]["fragment_sha256"]},
        "anon_no": "ANON-0003",
        "slip_id": "CORR-SLIP-20261203-001",
        "landing": s1_landing,
        "redeemer": {"teacher_id": "T-XG-01", "name": "周砚秋"},
        "recusal_drill": {"recused_teacher": "EXT-T-102", "transfer": transfer, "audit": audit_a["recusal_reassignment_audit"]},
        "disconnect_drill": disc,
        "batch_audit": {k: audit_a[k] for k in ("ok", "grade_rows", "duplicate_anons", "grader_by_anon")},
        "case_dir": str(s1_dir),
    }

    # ================================================================ S2
    s2_dir = _case_dir(desk, "S2-ENV-SWAP")
    submission_s2 = dict(appeal_007)
    submission_s2.update({
        "scenario": "S2_ONLY_SWAP_SUBMITTED_ENV_TO_OTHER_INSTALLED_PACKAGE_WITHOUT_THEN_GLOSS",
        "submitted_environment_id": world.ENV_B_ID,
        "historical_materials_attached": [],
        "note": "只换考试环境为已装包 B（仅含后来同名修正 1.1.0），且不提供原复核台历史认定材料",
    })
    write_json(s2_dir / "submission.json", submission_s2)
    exam_p2_path = desk / "exams" / "EXAM-XG-C3-YW-20261128-P2.json"
    events_before_s2 = len(read_json(exam_p2_path)["score_ledger_events"])
    ev2 = restore_evidence(desk, environment=world.ENV_B_ID, word="2013",
                          exam_held_at=T_EXAM_A, crosscheck=None, case_id="S2-ENV-SWAP")
    write_json(s2_dir / "evidence-pack.json", ev2)
    events_after_s2 = len(read_json(exam_p2_path)["score_ledger_events"])
    s2_ok = (ev2["status"] == "EVIDENCE_UNRESOLVED_VERSION" and not ev2["adjudication_allowed"]
             and ev2["pinned_fragment"] is None
             and any(c["version"] == "1.1.0" for c in ev2["current_or_other_candidates"])
             and events_before_s2 == events_after_s2)
    assertions.check("S2 换包且无历史材料：版本不可还原，拒绝借 1.1.0 现值改分，成绩账无新增",
                     s2_ok, {"status": ev2["status"], "blockers": ev2["blockers"],
                             "current": ev2["current_or_other_candidates"],
                             "events_before": events_before_s2, "events_after": events_after_s2})
    ledger.append("scenario_blocked", {"case": "S2", "reason": ev2["blockers"], "status": ev2["status"]},
                   case_id="APPEAL-2026-1203-007")
    report["scenarios"]["S2_ENV_SWAP"] = {
        "title": "换成不含当时释义的另一已装包且无历史认定 → 不得改原分",
        "status": "NOT_GRADED_EVIDENCE_VERSION_UNRESOLVED",
        "reason_codes": ev2["blockers"],
        "evidence_status": ev2["status"],
        "observed_current_value": ev2["current_or_other_candidates"],
        "rule": ev2["rule"],
        "slip_issued": False,
        "exam_ledger_events_before": events_before_s2,
        "exam_ledger_events_after": events_after_s2,
        "case_dir": str(s2_dir),
    }

    # ================================================================ S3
    s3_dir = _case_dir(desk, "S3-RECUSAL-GATE")
    s3_state = s3_dir / "seat-state"
    shutil.copytree(desk / "seat-state", s3_state, dirs_exist_ok=True)
    # S3 使用独立席位状态：课时重置为满额，只加入唯一可用教师 T-101 的当次回避。
    write_json(s3_state / "quota.json", {"policy": read_json(desk / "seat-state" / "quota.json")["policy"],
                                         "consumed_units": 0, "consumptions": []})
    recusal_s3 = read_json(s3_state / "recusal-list.json")
    recusal_s3["entries"] = [{
        "recusal_id": "RECUSE-S3-SOLE-GRADER-EXT-T-101",
        "teacher_id": "EXT-T-101",
        "effective_at": T_RECUSAL,
        "reason": "该申诉当次唯一可用教师 EXT-T-101 当天参与同一笔基础编写，临时判定回避",
        "relation": "唯一可用教师当次回避关系（任务规定只加入此关系）",
        "scope": "session:S3-SOLE-GRADER",
        "status": "ACTIVE",
    }]
    write_json(s3_state / "recusal-list.json", recusal_s3)

    ev3 = restore_evidence(desk, environment=world.ENV_A_ID, word="2013",
                           exam_held_at=T_EXAM_A, crosscheck=xc, case_id="S3-RECUSAL-GATE")
    write_json(s3_dir / "evidence-pack.json", ev3)
    artifact_s3 = make_artifact_for_s3(spec_a, fragments)
    write_json(s3_dir / "anonymous-artifact-ANON-0003.json", artifact_s3)

    gate3 = SeatGate(desk, state_dir=s3_state)
    gate_checks: list[dict[str, Any]] = []
    permission_ok = False
    recusal_block: dict[str, Any] = {}
    quota_ok = False
    try:
        perm = gate3.check_appeal_permission("STU-XG-3017", "EXAM-XG-C3-YW-20261128-P2")
        permission_ok = True
        gate_checks.append({"gate": "appeal_permission", "result": perm})
    except GateError as exc:
        gate_checks.append({"gate": "appeal_permission", "error_code": exc.code, "message": str(exc)})
    try:
        q = gate3.check_quota(1)
        quota_ok = True
        gate_checks.append({"gate": "quota", "result": q})
    except GateError as exc:
        gate_checks.append({"gate": "quota", "error_code": exc.code, "message": str(exc)})
    try:
        gate3.check_grader_recusal("EXT-T-101", session_id="S3-SOLE-GRADER")
        recusal_block = {"blocked": False}
    except GateError as exc:
        recusal_block = {"blocked": True, "error_code": exc.code, "message": str(exc)}
        gate_checks.append({"gate": "grader_recusal", "error_code": exc.code, "message": str(exc)})
    write_json(s3_dir / "gate-checks.json", {"checks": gate_checks, "seat_snapshot": gate3.snapshot()})
    s3_ok = (ev3["status"] == "EVIDENCE_COMPLETE_SAME_VERSION" and permission_ok and quota_ok
             and recusal_block.get("blocked") and not (s3_dir / "slip.json").exists()
             and gate3.quota_doc.get("consumed_units", 0) == 0)
    assertions.check("S3 证据/许可/课时均通过，但唯一可用教师回避 → 不得发订正、不耗课时",
                     s3_ok, {"evidence": ev3["status"], "permission_ok": permission_ok,
                             "quota_ok": quota_ok, "recusal": recusal_block})
    ledger.append("scenario_blocked", {"case": "S3", "reason": recusal_block.get("error_code"),
                                        "teacher": "EXT-T-101"}, case_id="APPEAL-2026-1203-007")
    report["scenarios"]["S3_RECUSAL_GATE"] = {
        "title": "恢复原考试来源，仅加入唯一可用教师当次回避 → 不得发订正",
        "status": "NOT_GRADED_RECUSAL_NO_ELIGIBLE_GRADER",
        "evidence_status": ev3["status"],
        "gate_checks": gate_checks,
        "block_reason": recusal_block,
        "slip_issued": False,
        "quota_consumed": 0,
        "case_dir": str(s3_dir),
    }

    # ================================================================ S4
    s4_dir = _case_dir(desk, "S4-STRANGER-ENTRY")
    spec_b = read_json(desk / "fixtures" / "batch-specs" / f"{BATCH_B}.json")
    appeal_014 = read_json(desk / "fixtures" / "appeal-forms" / "APPEAL-2026-1203-014.json")
    ev18 = restore_evidence(desk, environment=world.ENV_A_ID, word="2018",
                            exam_held_at=T_EXAM_B, crosscheck=xc, case_id="S4-STRANGER-ENTRY")
    write_json(s4_dir / "evidence-pack-2018.json", ev18)
    assertions.check("S4 陌生考题 2018 锁定 1.0.0/FRAG-G2018-V100",
                     ev18["status"] == "EVIDENCE_COMPLETE_SAME_VERSION"
                     and ev18["pinned_fragment"]["fragment_id"] == "FRAG-G2018-V100",
                     ev18.get("pinned_fragment") and ev18["pinned_fragment"].get("fragment_id"))
    workspace_b = build_batch_workspace(desk, s4_dir, spec_b, fragments, seal)
    packets_b = create_external_packets(desk, spec_b, workspace_b)
    write_external_view_sample(desk, BATCH_B, "ANON-1001", workspace_b["artifacts"]["ANON-1001"])
    token_map_b = _token_by_anon(workspace_b)
    grades_b = _write_grade_sheets(desk, spec_b, workspace_b, token_map_b)
    for anon, grade in grades_b.items():
        ingest_grade(s4_dir, grade, state_dir=desk / "seat-state")
    _regenerate_packet_manifests(desk, BATCH_B)
    audit_b = audit_batch(s4_dir, spec_b)
    write_json(s4_dir / "batch-audit.json", audit_b)
    assertions.check("S4 批次 B 审计通过（陌生考题入口）", audit_b["ok"],
                     {"grade_rows": audit_b["grade_rows"], "duplicate": audit_b["duplicate_anons"]})
    quota_pre_b = gate_main.check_quota(len(spec_b["artifacts"]))
    quota_consume_b = gate_main.consume_quota(case_id="S4-STRANGER-ENTRY", anon_no=BATCH_B,
                                             grade_id=f"BATCH-GRADES-{BATCH_B}", units=len(spec_b["artifacts"]))
    grades_b_rows = {g["anon_no"]: g for g in read_jsonl_safe(s4_dir / "batch" / "grades.jsonl")}
    s4_landing = None
    for spec_art in spec_b["artifacts"]:
        anon = spec_art["anon_no"]
        key = _vault_case_key(vault, BATCH_B, anon)
        ident = vault["case_keys"][key]
        row = grades_b_rows[anon]
        corr = compute_correction(teacher_awarded=row["teacher_awarded"],
                                   original_awarded=ident["original_awarded"],
                                   points=spec_art["points"], total_before=ident["total_before"])
        if corr["has_correction"] and ident.get("appeal_id") == "APPEAL-2026-1203-014":
            gate_main.check_appeal_permission(ident["student_id"], ident["exam_id"])
            gate_main.check_grader_recusal(row["teacher_id"], batch_id=BATCH_B)
            slip = issue_correction_slip(
                desk, s4_dir, appeal_id=appeal_014["appeal_id"], batch_id=BATCH_B, anon_no=anon,
                case_key=key, correction=corr, pinned=fragments[spec_art["fragment_id"]], grade_row=row,
                slip_seq=SLIP_SEQ_014, ledger=ledger)
            receipt = redeem(desk, slip=slip, redeemer_teacher_id="T-XG-02",
                             redeemer_name="陆明", ledger=ledger)
            s4_landing = receipt["landing"]
            assertions.check("S4 不同学员苏晚的陌生考题订正落到 EXAM-...20261130-P1，85→89",
                             s4_landing["student_name"] == "苏晚"
                             and s4_landing["student_id"] == "STU-XG-3091"
                             and s4_landing["exam_id"] == "EXAM-XG-C3-YW-20261130-P1"
                             and s4_landing["score"]["total_before"] == 85
                             and s4_landing["score"]["total_after"] == 89, s4_landing)
    report["scenarios"]["S4_STRANGER_ENTRY"] = {
        "title": "陌生考题与不同学员入口 → 第二次真订正",
        "status": "CORRECTION_ISSUED_AND_REDEEMED",
        "appeal_id": appeal_014["appeal_id"],
        "evidence_status": ev18["status"],
        "pinned_version": {"list_id": ev18["pinned_fragment"]["list_id"],
                           "version": ev18["pinned_fragment"]["version"],
                           "fragment_id": ev18["pinned_fragment"]["fragment_id"]},
        "anon_no": "ANON-1001",
        "slip_id": "CORR-SLIP-20261203-002",
        "landing": s4_landing,
        "redeemer": {"teacher_id": "T-XG-02", "name": "陆明"},
        "batch_audit": {"ok": audit_b["ok"], "grade_rows": audit_b["grade_rows"]},
        "case_dir": str(s4_dir),
    }
    ledger.append("scenario_completed", {"case": "S4", "landing": s4_landing})

    # ================================================================ 外校可见审计
    allowed_hashes = {f["fragment_sha256"] for f in fragments.values()}
    visibility = audit_all_packets(desk, [BATCH_A, BATCH_B], vault, allowed_hashes)
    report["external_visibility"] = {
        "ok": visibility["ok"], "packet_count": visibility["packet_count"],
        "summary": [{"batch_id": p.get("batch_id"), "packet": p["packet"], "ok": p["ok"],
                     "scanned_files": len(p["scanned_files"]),
                     "forbidden_hits": p["forbidden_hits"], "manifest_self_consistent": p["manifest_self_consistent"]}
                    for p in visibility["packets"]],
        "sample_views": ["exports/external-view-ANON-0003.md", "exports/external-view-ANON-1001.md"],
    }
    report["teacher_roster"] = {
        t["teacher_id"]: {"name": t["name"], "school_name": t.get("school_name", t.get("role", ""))}
        for group in ("original_teachers", "external_graders") for t in world.TEACHERS[group]
    }
    assertions.check("外校包审计：所有包仅含锁定 1.0.0 片段与匿名件，无具名/后来版本泄漏",
                     visibility["ok"], {"packet_count": visibility["packet_count"],
                                         "hits": [h for p in visibility["packets"] for h in p["forbidden_hits"]]})

    # ================================================================ 账本与汇总
    chain = ledger.verify_chain()
    assertions.check("申诉哈希链完整", chain["ok"], chain)
    quota_final = gate_main.snapshot()
    report["quota"] = {"policy_max": gate_main.quota_doc["policy"]["max_review_units"],
                       "consumed_units": quota_final["consumed_units"],
                       "note": "批次 A 8 份 + 批次 B 2 份 = 10 课时份；S3 拦截不消耗；S3 独立状态额度仍为 20"}
    report["ledger"] = chain
    report["ok"] = assertions.ok
    report["assertions"] = assertions.items

    reports_dir = ensure_dir(desk / "reports")
    write_json(reports_dir / "appeal-drill-report.json", report)
    from .report_md import render_markdown

    md_path = reports_dir / "appeal-drill-report.md"
    md_path.write_text(render_markdown(report), encoding="utf-8")
    ledger.append("report_written", {"report_json": str(reports_dir / "appeal-drill-report.json"),
                                     "report_md": str(md_path), "ok": report["ok"]})
    # 报告写入后再验一次链（含 report_written 记录）。
    report["ledger_after_report"] = ledger.verify_chain()
    write_json(reports_dir / "appeal-drill-report.json", report)
    return report


def make_artifact_for_s3(spec_a: dict[str, Any], fragments: dict[str, dict[str, Any]]) -> dict[str, Any]:
    from .booklet import make_anonymous_artifact

    raw = next(a for a in spec_a["artifacts"] if a["anon_no"] == "ANON-0003")
    spec_art = dict(raw, _batch_id=spec_a["batch_id"])
    return make_anonymous_artifact(spec_art, fragments[raw["fragment_id"]])
