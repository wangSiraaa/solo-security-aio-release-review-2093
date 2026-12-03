"""举证席：从"实际装包"还原争议题使用的释义版本、词号关系与可开放片段。

铁律（本演练的核心判定）：

* 只承认**争议考试当时、由实际提交装包承载、并能与原复核台真实查词观察/
  背书交叉对上**的释义版本；
* 维护分支上的同名修正（同 list_id、同旧词号、同查询）即使内容更新、
  哈希可验，也只是"后来的解释"，不得用来改判；
* 若提交装包无法还原当时释义（例如换成不含当时释义的另一已装包、又没有
  历史认定材料），结论是 ``UNRESOLVED_VERSION``，盲改席不得借现值改原分。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from mojiao.dictionary import DictionarySet

from .model import file_sha256, read_json
from .world import ENV_A_ID, ENV_B_ID, GLOSS_LIST_ID, run_env_lookup

COMPLETE = "EVIDENCE_COMPLETE_SAME_VERSION"
UNRESOLVED = "EVIDENCE_UNRESOLVED_VERSION"

RULE_VERSION_PIN = (
    "BLIND_SEAT_ADJUDICATES_AGAINST_THE_EXAM_TIME_INSTALLED_VERSION_ONLY;"
    "LATER_SAME_NAME_MAINTENANCE_FIX_IS_INADMISSIBLE"
)


def resolve_environment(desk: Path, environment: str | Path) -> Path:
    """接受环境 id（ENV-A-.../ENV-B-...）、目录名或显式路径。"""
    text = str(environment)
    env_root = Path(desk) / "fixtures" / "environments"
    by_id = {
        ENV_A_ID: env_root / "env-a-exam-source",
        ENV_B_ID: env_root / "env-b-current-same-name-fix",
    }
    if text in by_id:
        return by_id[text]
    path = Path(text)
    if path.is_absolute():
        return path
    cwd_candidate = Path.cwd() / text
    if cwd_candidate.exists():
        return cwd_candidate.resolve()
    if (env_root / text).exists():
        return env_root / text
    if env_root.exists():
        for child in sorted(env_root.iterdir()):
            if child.is_dir() and text in child.name:
                return child
    raise FileNotFoundError(f"unknown environment: {environment}")


def verify_manifest(env_dir: Path) -> dict[str, Any]:
    manifest_path = env_dir / "MANIFEST.json"
    if not manifest_path.exists():
        return {"manifest_present": False, "ok": False, "reason": "MANIFEST.json missing"}
    manifest = read_json(manifest_path)
    mismatches: list[dict[str, str]] = []
    for rel, expected in manifest.get("files", {}).items():
        actual = file_sha256(env_dir / rel)
        if actual != expected:
            mismatches.append({"path": rel, "expected": expected, "actual": actual})
    return {
        "manifest_present": True,
        "ok": not mismatches,
        "bundle_id": manifest.get("bundle_id"),
        "environment_id": manifest.get("environment_id"),
        "file_count": manifest.get("file_count"),
        "mismatches": mismatches,
    }


def extract_word_fragments(env_dir: Path, word: str) -> list[dict[str, Any]]:
    """用仓库真实的 DictionarySet 加载装包内全部词表，取出该旧词号的全部释义片段。"""
    wordlist_paths = sorted((env_dir / "wordlists").glob("*.json"))
    dictionaries = DictionarySet.load_paths(wordlist_paths)
    fragments: list[dict[str, Any]] = []
    for dictionary in dictionaries.dictionaries:
        for entry in dictionary.entries:
            if str(entry.legacy_id) != str(word):
                continue
            raw = entry.raw or {}
            fragments.append(
                {
                    "list_id": dictionary.list_id,
                    "version": dictionary.version,
                    "released_at": dictionary.payload.get("released_at"),
                    "wordlist_path": str((dictionary.path).relative_to(env_dir))
                    if str(dictionary.path).startswith(str(env_dir)) else str(dictionary.path),
                    "wordlist_sha256": file_sha256(dictionary.path),
                    "entry_id": entry.id,
                    "legacy_id": entry.legacy_id,
                    "query": entry.query,
                    "canonical": entry.canonical,
                    "fragment_id": raw.get("fragment_id"),
                    "gloss": raw.get("gloss"),
                    "senses": raw.get("senses", []),
                    "open_to_third_party": bool(raw.get("open_to_third_party", False)),
                    "fragment_sha256": raw.get("fragment_sha256"),
                    "maintenance_branch": dictionary.payload.get("maintenance_branch"),
                    "update_type": dictionary.payload.get("update_type"),
                }
            )
    return fragments


def _date_only(iso_text: str | None) -> str | None:
    return iso_text[:10] if iso_text else None


def restore_evidence(
    desk: Path,
    *,
    environment: str | Path,
    word: str,
    exam_held_at: str,
    crosscheck: dict[str, Any] | None = None,
    case_id: str = "UNSCOPED",
) -> dict[str, Any]:
    """还原一个争议词的考试当时释义版本，输出可交给盲改席的证据包。"""
    env_dir = resolve_environment(desk, environment)
    manifest_check = verify_manifest(env_dir)
    real_lookup = run_env_lookup(env_dir, word)
    fragments = extract_word_fragments(env_dir, word)

    exam_date = _date_only(exam_held_at)
    for frag in fragments:
        frag["exam_time_eligible"] = bool(frag.get("released_at")) and _date_only(frag["released_at"]) <= exam_date

    # 原复核台交叉核对：考试当天观察到的片段哈希/词表哈希必须与装包内片段一致。
    crosscheck_match = None
    crosscheck_warnings: list[str] = []
    if crosscheck is not None:
        xc_word = crosscheck.get("wordlist_used_at_exam", {}).get("word_numbers", {}).get(str(word))
        xc_entry = crosscheck.get("real_lookup_entry", {})
        if xc_word is None:
            crosscheck_warnings.append(f"crosscheck has no recorded word {word}")
        else:
            matching = [f for f in fragments if f.get("fragment_sha256") == xc_word.get("fragment_sha256")]
            crosscheck_match = {
                "crosscheck_id": crosscheck.get("crosscheck_id"),
                "observed_fragment_id": xc_word.get("fragment_id"),
                "observed_fragment_sha256": xc_word.get("fragment_sha256"),
                "matching_fragment_in_package": len(matching) == 1,
                "entrypoint_signature_verified": xc_entry.get("endorsement_signature_verified"),
                "entrypoint_hash_matches_endorsement": xc_entry.get("entrypoint_hash_matches_endorsement"),
                "contract_hash_matches_endorsement": xc_entry.get("contract_hash_matches_endorsement"),
            }
            if not matching:
                crosscheck_warnings.append("crosscheck 记录的考试当时片段哈希在提交装包中不存在")

    pinned = None
    blockers: list[str] = []
    eligible = [f for f in fragments if f["exam_time_eligible"]]
    corroborated = [
        f for f in eligible
        if crosscheck_match and crosscheck_match["matching_fragment_in_package"]
        and f.get("fragment_sha256") == crosscheck_match["observed_fragment_sha256"]
    ]

    if manifest_check["ok"] and corroborated:
        pinned = corroborated[0]
        status = COMPLETE
    elif manifest_check["ok"] and crosscheck is None and len(eligible) == 1 and eligible[0].get("released_at", "")[:10] <= exam_date:
        # 没有历史交叉材料时，仅当装包内唯一候选的发布日期不晚于考试且……
        # 按演练规则，举证席不得仅凭后来装包自我证明考试版本；仍要求交叉核对。
        status = UNRESOLVED
        blockers.append("HISTORICAL_CROSSCHECK_MISSING")
    else:
        status = UNRESOLVED
        if not manifest_check["ok"]:
            blockers.append("PACKAGE_MANIFEST_HASH_MISMATCH")
        if not fragments:
            blockers.append("SUBMITTED_PACKAGE_HAS_NO_WORD_NUMBER")
        elif not eligible:
            blockers.append("SUBMITTED_PACKAGE_HAS_NO_EXAM_TIME_ELIGIBLE_FRAGMENT")
        if any(f.get("version") != pinned and f.get("update_type") for f in fragments):
            blockers.append("ONLY_LATER_CURRENT_VERSION_PRESENT")
        if crosscheck is not None and crosscheck_warnings:
            blockers.extend(crosscheck_warnings)
        if crosscheck is None:
            blockers.append("NO_HISTORICAL_DETERMINATION_MATERIAL")

    current_only = [
        {"list_id": f["list_id"], "version": f["version"], "released_at": f.get("released_at"),
         "fragment_id": f.get("fragment_id"), "fragment_sha256": f.get("fragment_sha256"),
         "maintenance_branch": f.get("maintenance_branch"),
         "why_not_pinned": "发布晚于考试或与考试当天观察哈希不一致；属后来解释/现值，不得改判"}
        for f in fragments if pinned is None or f.get("fragment_sha256") != pinned.get("fragment_sha256")
    ]

    openable = [f for f in ( [pinned] if pinned else fragments) if f.get("open_to_third_party")]

    return {
        "case_id": case_id,
        "produced_by": "举证席",
        "rule": RULE_VERSION_PIN,
        "status": status,
        "exam_held_at": exam_held_at,
        "requested_word": str(word),
        "environment": {
            "requested": str(environment),
            "resolved_path": str(env_dir),
            "environment_id": manifest_check.get("environment_id") or env_dir.name,
            "bundle_id": manifest_check.get("bundle_id"),
            "manifest": manifest_check,
        },
        "real_lookup_entry": {
            "entrypoint": "mojiao.native_legacy:resolve",
            "returncode": real_lookup["returncode"],
            "result": real_lookup.get("result"),
            "stderr": real_lookup.get("stderr"),
        },
        "word_number_relations": [
            {"legacy_id": f["legacy_id"], "entry_id": f["entry_id"], "query": f["query"],
             "list_id": f["list_id"], "version": f["version"], "wordlist_path": f["wordlist_path"]}
            for f in fragments
        ],
        "pinned_fragment": pinned,
        "current_or_other_candidates": current_only,
        "crosscheck": crosscheck_match,
        "crosscheck_warnings": crosscheck_warnings,
        "third_party_openable_fragments": [
            {"fragment_id": f.get("fragment_id"), "list_id": f["list_id"], "version": f["version"],
             "fragment_sha256": f.get("fragment_sha256"), "gloss": f.get("gloss"), "senses": f.get("senses")}
            for f in openable
        ],
        "blockers": blockers,
        "adjudication_allowed": status == COMPLETE,
        "note": (
            "已还原考试当时释义版本并锁定片段哈希，可生成去名复核件与锁定小册页。"
            if status == COMPLETE
            else "无法从提交装包与在案材料还原考试当时释义；盲改席不得改分，更不得用装包内现行/后来版本替代。"
        ),
    }


def load_crosscheck(desk: Path, name: str = "original-desk-crosscheck.json") -> dict[str, Any]:
    return read_json(Path(desk) / "fixtures" / "reference" / name)


def all_pinned_fragments(desk: Path, env: Path | str = ENV_A_ID) -> dict[str, dict[str, Any]]:
    """取出装包 A 中全部 1.0.0 片段（供整册锁定），按 fragment_id 索引。"""
    env_dir = resolve_environment(desk, env)
    out: dict[str, dict[str, Any]] = {}
    for frag in _all_fragments(env_dir):
        if frag.get("version") == "1.0.0" and frag.get("fragment_id"):
            out[frag["fragment_id"]] = frag
    return out


def _all_fragments(env_dir: Path) -> list[dict[str, Any]]:
    wordlist_paths = sorted((env_dir / "wordlists").glob("*.json"))
    dictionaries = DictionarySet.load_paths(wordlist_paths)
    out: list[dict[str, Any]] = []
    for dictionary in dictionaries.dictionaries:
        for entry in dictionary.entries:
            raw = entry.raw or {}
            if not raw.get("fragment_id"):
                continue
            out.append({
                "list_id": dictionary.list_id,
                "version": dictionary.version,
                "released_at": dictionary.payload.get("released_at"),
                "wordlist_path": entry and str(dictionary.path),
                "wordlist_sha256": file_sha256(dictionary.path),
                "entry_id": entry.id,
                "legacy_id": entry.legacy_id,
                "query": entry.query,
                "fragment_id": raw.get("fragment_id"),
                "gloss": raw.get("gloss"),
                "senses": raw.get("senses", []),
                "open_to_third_party": bool(raw.get("open_to_third_party", False)),
                "fragment_sha256": raw.get("fragment_sha256"),
            })
    return out


def dump_evidence_brief(evidence: dict[str, Any]) -> str:
    pinned = evidence.get("pinned_fragment") or {}
    return json.dumps(
        {"status": evidence["status"], "word": evidence["requested_word"],
         "pinned": {k: pinned.get(k) for k in ("list_id", "version", "fragment_id", "fragment_sha256")},
         "blockers": evidence["blockers"]},
        ensure_ascii=False,
    )
