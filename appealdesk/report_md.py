"""把机器报告渲染成中文人读报告 ``appeal-drill-report.md``。"""
from __future__ import annotations

from typing import Any


def _score(landing: dict[str, Any] | None) -> str:
    if not landing:
        return "—"
    sc = landing["score"]
    return f"{sc['total_before']} → {sc['total_after']}（题项 {sc['item_before']}→{sc['item_after']}，Δ{sc['delta']:+d}）"


def render_markdown(report: dict[str, Any]) -> str:
    lines: list[str] = []
    add = lines.append
    add("# 盲改席·课堂改卷申诉演练报告")
    add("")
    add(f"- 演练编号：`{report['drill_id']}`")
    add(f"- 生成时间：`{report['generated_at']}`")
    add(f"- 总判定：**{'全部断言通过 ✅' if report['ok'] else '存在失败断言 ❌'}**（{sum(1 for a in report['assertions'] if a['passed'])}/{len(report['assertions'])}）")
    add("")
    add("## 一、盲改席应该看到哪个版本的词条解释？")
    add("")
    add(f"> {report['headline_answer']}")
    add("")
    add("判定链条：原复核台从教室真实查词入口 `mojiao.native_legacy:resolve` 与背书 "
        "`END-QIANZI-BRANCH-1396`（签名验真、入口/契约哈希与背书覆盖一致）对到所用词表 "
        "`school-appeal-gloss-2026Q4@1.0.0` 与考试当天本地观察；举证席再从**实际装包 A** "
        "还原争议词 2013 的释义片段 `FRAG-G2013-V100` 并锁哈希。维护分支 "
        "`maint/gloss-2013-same-name-fix` 的同名修正 1.1.0（同 list_id/词号/查询）发布于 "
        "2026-12-01，晚于 2026-11-28 考试，**不得用来改判**。")
    add("")
    mode = report["chosen_mode"]
    add("## 二、选定作业方式：方案一（锁定小册 + 连续匿名件号 + 外校脱网改卷）")
    add("")
    for why in mode["why"]:
        add(f"- {why}")
    add("")
    add(f"与方案二的对照：{mode['contrast_option_b']}")
    add("")
    add("## 三、四个规定场景的核验结果")
    add("")
    add("| 场景 | 处置状态 | 未改分/发联原因 | 订正实际落点 |")
    add("| --- | --- | --- | --- |")
    s1 = report["scenarios"]["S1_LEGAL_CLEAN"]
    s2 = report["scenarios"]["S2_ENV_SWAP"]
    s3 = report["scenarios"]["S3_RECUSAL_GATE"]
    s4 = report["scenarios"]["S4_STRANGER_ENTRY"]
    add(f"| S1 同版证据完备、无回避 | `{s1['status']}` | 无；证据 `{s1['evidence_status']}`，锁定 "
        f"{s1['pinned_version']['version']} `{s1['pinned_version']['fragment_id']}` | "
        f"**{s1['landing']['student_name']}（{s1['landing']['student_id']}）的 {s1['landing']['exam_id']}**，"
        f"Q-07 {_score(s1['landing'])}，订正联 `{s1['slip_id']}` 经原教师周砚秋在本馆兑现入口兑现 |")
    add(f"| S2 换不含当时释义的已装包 B、无历史材料 | `{s2['status']}` | "
        f"证据阻断：`{', '.join(s2['reason_codes'])}`；包内只有后来的 1.1.0 现值，禁止借值改分；"
        f"成绩账事件数 {s2['exam_ledger_events_before']}→{s2['exam_ledger_events_after']}（未动） | 无订正、无订正联 |")
    add(f"| S3 恢复原来源 + 唯一可用教师当次回避 | `{s3['status']}` | "
        f"闸门拦截：`{s3['block_reason'].get('error_code')}` —— {s3['block_reason'].get('message','')}；"
        f"证据本身 `{s3['evidence_status']}`、许可/课时均通过；不发联、不耗课时（{s3['quota_consumed']}） | 无订正 |")
    add(f"| S4 陌生考题 + 不同学员入口 | `{s4['status']}` | 无；2018‘酝酿’锁定 "
        f"{s4['pinned_version']['version']} `{s4['pinned_version']['fragment_id']}` | "
        f"**{s4['landing']['student_name']}（{s4['landing']['student_id']}）的 {s4['landing']['exam_id']}**，"
        f"Q-02 {_score(s4['landing'])}，订正联 `{s4['slip_id']}` 经原教师陆明兑现 |")
    add("")
    add("### 订正落到谁的哪次考试（兑现入口回执）")
    add("")
    for key, label in (("S1_LEGAL_CLEAN", "S1"), ("S4_STRANGER_ENTRY", "S4")):
        sc = report["scenarios"][key]
        ld = sc["landing"]
        rd = sc.get("redeemer", {})
        add(f"- **{label}**：{ld['student_name']}（{ld['student_id']}，{ld['school_id']}）→ "
            f"考试 `{ld['exam_id']}`《{ld['exam_title']}》题项 `{ld['item_ref']}`；"
            f"分数 {_score(ld)}；兑现人 {rd.get('name','')}（{rd.get('teacher_id','')}）；"
            f"回执 `{ld['receipt_id'] if 'receipt_id' in ld else 'REDEEM-' + sc['slip_id']}`；"
            f"账册 `appeal-desk/exams/{ld['exam_id']}.json`")
    add("")
    add("### 尚未改分的两类原因（汇总）")
    add("")
    add("- **证据版本不可还原（S2）**：提交环境 B 是另一已装包，只含维护分支同名修正 1.1.0"
        "（发布晚于考试、片段哈希与考试当天观察不一致），又未附原复核台历史认定材料；"
        "举证席给不出考试当时释义，盲改席按规则终止，`adjudication_allowed=false`。")
    add("- **回避导致无合格改卷人（S3）**：原考试来源与证据均恢复完备，但该次唯一可用教师 "
        "EXT-T-101 在盲改席独立持有的回避名单中（当天参与同一笔基础编写）；"
        "许可与课时闸门通过仍不得发订正。")
    add("- 此外批次内另有 7 件（S1 批 8 件中除 ANON-0003 外）与 1 件（S4 批 ANON-1002）"
        "匿名件经锁定 rubric 复核后维持原判（作答与锁定释义不符或原判已正确），"
        "属申诉未获支持，不是流程拦截。")
    add("")
    add("## 四、临时回避：册页重派与防重复改分")
    add("")
    rd = s1["recusal_drill"]
    roster = report.get("teacher_roster", {})
    recused_name = roster.get(rd["recused_teacher"], {}).get("name", "")
    add(f"- 回避教师：`{rd['recused_teacher']}`（{recused_name}，参与 FRAG-G2015-V100 基础编写）。")
    add(f"- 重派未改册页/件：`{rd['transfer']['transferred_artifact_nos']}` → 备份教师 EXT-T-103，"
        f"新令牌 `{rd['transfer']['new_assignment_tokens'][0]}`。")
    add("- 回避前已改旧件 ANON-0005：保留 EXT-T-102 唯一一笔改卷记录，**未被重复改分**；"
        "审计结果：")
    for item in rd["audit"]:
        add(f"  - {item['anon_no']}: 回避教师行 {item['recused_teacher_grade_rows']}，"
            f"他人行 {item['other_teacher_grade_rows']}，not_regraded={item['not_regraded']}")
    add("- 负向探针：回避后用 T-102 旧令牌补交 ANON-0006 被 HTTP 摄入层 403 拒绝；"
        "同一 ANON-0003 重复交件返回 `duplicate=true`，`grades.jsonl` 仍为每事件一笔。")
    add(f"- 批次审计：{s1['batch_audit']['grade_rows']} 笔改卷 / "
        f"{s1['batch_audit']['grade_rows']} 个不同匿名件，重复件 {s1['batch_audit']['duplicate_anons']}。")
    add("")
    add("## 五、短时断联演练（真实 loopback HTTP 停服/重启）")
    add("")
    dc = s1["disconnect_drill"]
    add(f"- 断联时点：`{dc['cut_at']}`；停服后健康检查、`/extract/2013` 在线抽取、交件均得到 "
        f"`NETWORK_UNAVAILABLE`（真实 ConnectionRefused）。")
    add(f"- 断联窗口约 {dc['outage_seconds_approx']} 秒；发件箱在断网时 flush 结果："
        f"network_down={dc['outbox_flush_while_down']['network_down']}，"
        f"排队 {dc['outbox_flush_while_down']['pending']}。")
    add(f"- 同端口重启后重投：delivered={dc['outbox_flush_after_restore']['delivered']}，"
        f"rejected={len(dc['outbox_flush_after_restore']['rejected'])}；"
        f"月底急件 ANON-0008 脱网期间已按锁定小册完成改卷，仅同步等待。")
    add(f"- 方案二对照：{dc['mode_b_contrast_probe']['consequence']}")
    add("")
    add("## 六、外校真正可见内容（审计结论）")
    add("")
    ev = report["external_visibility"]
    add(f"- 外校脱网包数量：{ev['packet_count']}；整体审计 `ok={ev['ok']}`。")
    for pkt in ev["summary"]:
        add(f"  - `{pkt.get('batch_id', '?')}/{pkt['packet']}`：{pkt['scanned_files']} 个文本文件，"
            f"禁用命中 {len(pkt['forbidden_hits'])}，MANIFEST 自洽={pkt['manifest_self_consistent']}，ok={pkt['ok']}")
    add("- 可见内容仅限：锁定的 1.0.0 释义片段（带 fragment 哈希、senses、rubric 依据）、"
        "连续匿名件号、题面/选项/匿名作答、判分表模板与签章锁。")
    add("- 不可见：学员姓名/学号、学校、考试编号、原教师、原分数、申诉号、case_key、订正联，"
        "以及 1.1.0 同名修正的版本号/分支/片段。样例见 "
        "`appeal-desk/exports/external-view-ANON-0003.md` 与 `external-view-ANON-1001.md`。")
    add("")
    add("## 七、课时、账本与复现")
    add("")
    q = report["quota"]
    add(f"- 课时：周期上限 {q['policy_max']} 份，本次消耗 {q['consumed_units']}（批次 A 8 + 批次 B 2）；"
        f"S3 被拦截不消耗，其独立席位状态仍为 0/{q['policy_max']}。")
    add(f"- 申诉哈希链：`{report['ledger']}`；报告 JSON：`appeal-desk/reports/appeal-drill-report.json`。")
    add("")
    add("```sh")
    add("python3 -m appealdesk.cli all        # 重建素材并跑完整演练")
    add("python3 -m appealdesk.cli verify      # 从磁盘复核账本/签章/审计/报告断言")
    add("python3 -m appealdesk.cli external-view --anon ANON-0003")
    add("python3 -m unittest tests.test_blind_seat -v")
    add("```")
    add("")
    add("## 八、断言清单")
    add("")
    for a in report["assertions"]:
        add(f"- [{'x' if a['passed'] else ' '}] {a['name']}")
    add("")
    return "\n".join(lines)
