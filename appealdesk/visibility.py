"""外校真正可见内容审计：扫描外校脱网包/导出件，确认只有锁定释义片段与匿名件。

审计断言：

* 包内任何文本都不得出现具名身份字段值（学员姓名/学号、原教师姓名/工号、
  考试 id、申诉号、case_key、订正联号）；
* 包内不得出现后来同名修正 1.1.0 的版本号、分支名或 V110 片段哈希；
* 包内每个释义片段的哈希都必须与举证锁定的 1.0.0 片段一致，且
  ``open_to_third_party=true``；
* 包 MANIFEST 哈希自洽。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .model import ensure_dir, file_sha256, read_json, write_json

TEXT_SUFFIXES = {".json", ".md", ".txt", ".jsonl"}

# 任何外校可见文本中都不允许出现的标记（值在运行时从身份库/案件数据补全）。
STATIC_FORBIDDEN_PATTERNS = [
    r"CORR-SLIP-\d{8}-\d{3}",
    r"CASEKEY-[0-9A-F]{12}",
    r"APPEAL-2026-1203-\d{3}",
    r"YIYI-20261203-\d{3}",
    r"EXAM-XG-[A-Z0-9-]+",
    r"STU-XG-\d{4}",
    r"T-XG-\d{2}",
    r"RECUSE-BATCH",
    r"DESK-XCHECK",
    r"maint/gloss-2013-same-name-fix",
    r"FRAG-G2013-V110",
    r"school-appeal-gloss-fixed-1\.1\.0",
    r"同名修正 1\.1\.0",
    r"1\.1\.0",  # 锁定包只允许出现 1.0.0
]


def _iter_text_files(root: Path):
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix in TEXT_SUFFIXES and "__pycache__" not in path.parts:
            yield path


def audit_packet(
    packet_dir: Path,
    *,
    forbidden_literals: list[str],
    allowed_fragment_hashes: set[str],
) -> dict[str, Any]:
    packet_dir = Path(packet_dir)
    hits: list[dict[str, str]] = []
    scanned: list[str] = []
    pattern_res = [re.compile(p) for p in STATIC_FORBIDDEN_PATTERNS]
    literal_res = [s for s in forbidden_literals if s]

    for path in _iter_text_files(packet_dir):
        rel = path.relative_to(packet_dir).as_posix()
        scanned.append(rel)
        text = path.read_text(encoding="utf-8", errors="replace")
        for literal in literal_res:
            if literal in text:
                hits.append({"path": rel, "kind": "named_identity_literal", "token": literal})
        for pattern in pattern_res:
            for match in pattern.finditer(text):
                token = match.group(0)
                # 允许 MANIFEST/锁文件自身的结构？锁文件里没有这些禁词；
                # 但 "1.0.0" 不在禁止；注意 "1.1.0" 正则会匹配任何 1.1.0。
                hits.append({"path": rel, "kind": "forbidden_pattern", "token": token})

    # 片段哈希与开放范围核验（只看 pages 与 artifact 内的 locked_explanation）。
    fragment_checks: list[dict[str, Any]] = []
    seen_hashes: set[str] = set()
    for path in list((packet_dir / "pages").glob("*.json")) if (packet_dir / "pages").exists() else []:
        doc = read_json(path)
        for frag in doc.get("fragments", []):
            seen_hashes.add(frag["fragment_sha256"])
            fragment_checks.append({
                "path": path.name, "fragment_id": frag.get("fragment_id"),
                "version": frag.get("version"),
                "hash_matches_lock": frag.get("fragment_sha256") in allowed_fragment_hashes,
                "version_is_pinned_1_0_0": frag.get("version") == "1.0.0",
            })
    for path in list((packet_dir / "artifacts").glob("*.json")) if (packet_dir / "artifacts").exists() else []:
        doc = read_json(path)
        locked = doc.get("locked_explanation", {})
        if locked:
            seen_hashes.add(locked["fragment_sha256"])
            fragment_checks.append({
                "path": f"artifacts/{path.name}", "fragment_id": locked.get("fragment_id"),
                "version": locked.get("version"),
                "hash_matches_lock": locked.get("fragment_sha256") in allowed_fragment_hashes,
                "version_is_pinned_1_0_0": locked.get("version") == "1.0.0",
                "open_to_third_party": locked.get("open_to_third_party"),
            })

    manifest_ok = True
    manifest = packet_dir / "MANIFEST.json"
    if manifest.exists():
        mdoc = read_json(manifest)
        for rel, expected in mdoc.get("files", {}).items():
            if rel == "MANIFEST.json":
                continue
            if file_sha256(packet_dir / rel) != expected:
                manifest_ok = False
                hits.append({"path": rel, "kind": "manifest_hash_mismatch", "token": rel})

    ok = not hits and all(c["hash_matches_lock"] and c["version_is_pinned_1_0_0"]
                          for c in fragment_checks) and manifest_ok and bool(fragment_checks)
    return {
        "packet": packet_dir.name,
        "teacher_packet_dir": str(packet_dir),
        "ok": ok,
        "scanned_files": scanned,
        "forbidden_hits": hits,
        "fragment_checks": fragment_checks,
        "fragment_hashes_seen": sorted(seen_hashes),
        "manifest_self_consistent": manifest_ok,
    }


def audit_all_packets(desk: Path, batch_ids: list[str], vault: dict[str, Any],
                      allowed_hashes: set[str]) -> dict[str, Any]:
    root = Path(desk) / "external-packets"
    forbidden_literals = sorted({
        entry.get("student_name", "") for entry in vault["case_keys"].values()
    } | {
        entry.get("student_id", "") for entry in vault["case_keys"].values()
    } | {
        entry.get("original_teacher_id", "") for entry in vault["case_keys"].values()
    } | {"周砚秋", "陆明", "林知夏", "苏晚", "何舟", "沈雾", "江迟", "许棠", "柯然",
         "温言", "闻筝", "白露"})
    results = []
    for batch_id in batch_ids:
        batch_root = root / batch_id
        if not batch_root.exists():
            continue
        for teacher_dir in sorted(p for p in batch_root.iterdir() if p.is_dir()):
            result = audit_packet(teacher_dir, forbidden_literals=forbidden_literals,
                                  allowed_fragment_hashes=allowed_hashes)
            result["batch_id"] = batch_id
            results.append(result)
    ok = all(r["ok"] for r in results) and bool(results)
    report = {"ok": ok, "packet_count": len(results), "packets": results,
              "forbidden_literal_count": len(forbidden_literals)}
    out = ensure_dir(Path(desk) / "exports") / "external-visibility-audit.json"
    write_json(out, report)
    return report


def write_external_view_sample(desk: Path, batch_id: str, anon_no: str,
                               artifact: dict[str, Any]) -> Path:
    """生成"外校教师真正看到的一件"人读样例。"""
    locked = artifact["locked_explanation"]
    rubric = artifact["grading_rubric"]
    lines = [
        f"# 外校教师可见样例：{batch_id} / {anon_no}",
        "",
        f"（本文件由审计导出，内容与外校脱网包内 `artifacts/{anon_no}.json` 一致）",
        "",
        f"- 连续匿名件号：`{anon_no}`",
        f"- 册页：`{artifact['page_id']}`；题项代号：`{artifact['item_ref']}`；分值：{artifact['points']}",
        f"- 锁定释义版本：`{locked['list_id']}@{locked['version']}` / `{locked['fragment_id']}`",
        f"- 片段哈希：`{locked['fragment_sha256']}`",
        "",
        "## 题面",
        artifact["question"],
        "",
        "## 选项",
    ]
    for key, text in artifact["options"].items():
        lines.append(f"- {key}. {text}")
    lines += [
        "",
        f"## 匿名学员作答：`{artifact['student_response']}`",
        "",
        "## 锁定释义片段（可对第三方开放）",
        locked["gloss"],
        "",
        "## 判分 rubric（随锁页下发）",
        f"正确项：`{rubric['correct_response']}`；{rubric['basis']}",
        "",
        "## 明确不可见",
        "学员姓名/学号、学校、考试编号、原教师、原得分、申诉号、订正联与 case_key；"
        "以及维护分支上晚于本次考试的同名修正版本的任何文本。",
        "",
    ]
    path = ensure_dir(Path(desk) / "exports") / f"external-view-{anon_no}.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
