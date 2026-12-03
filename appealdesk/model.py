"""共享路径、JSON/JSONL 读写与时间工具。

所有运行产物默认落在仓库根的 ``appeal-desk/``；测试可把 ``desk`` 指到
临时目录，整套流程不依赖固定绝对路径。
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from reviewdesk.hashing import canonical_hash, sha256_file  # noqa: F401  re-export

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DESK = REPO_ROOT / "appeal-desk"

# 固定的虚构业务时间线（演练叙述用；运行时记录另用真实 UTC 时间）。
T_EXAM_A = "2026-11-28T10:05:00+08:00"          # 争议考试 EXAM-...20261128-P2
T_LOOKUP_A = "2026-11-28T10:12:31+08:00"         # 考试当天真实查词观察
T_ORIG_GRADE_A = "2026-11-29T16:20:00+08:00"     # 原教师初判
T_FIX_110 = "2026-12-01T09:00:00+08:00"          # 维护分支同名修正 1.1.0 发布
T_EXAM_B = "2026-11-30T14:00:00+08:00"           # 陌生考题 E4 的考试
T_ORIG_GRADE_B = "2026-12-01T10:05:00+08:00"
T_APPEAL = "2026-12-03T08:30:00+08:00"           # 申诉单提交（今天）
T_RECUSAL = "2026-12-03T09:40:00+08:00"          # 批次进行中临时回避生效


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def desk_path(desk: Path, *parts: str) -> Path:
    return Path(desk, *parts)


def ensure_dir(path: str | Path) -> Path:
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_json(path: str | Path, payload: Any, *, indent: int = 2) -> Path:
    path = Path(path)
    ensure_dir(path.parent)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=indent, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


def read_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def append_jsonl(path: str | Path, record: dict[str, Any]) -> Path:
    path = Path(path)
    ensure_dir(path.parent)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    return path


def read_jsonl(path: str | Path) -> list[dict[str, Any]]:
    path = Path(path)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def file_sha256(path: str | Path) -> str:
    return sha256_file(path)


def hash_text(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def fragment_hash(list_id: str, version: str, fragment_id: str, gloss: str) -> str:
    """释义片段的内容哈希：绑定词表/版本/片段号与解释正文。"""
    return canonical_hash(
        {
            "list_id": list_id,
            "version": version,
            "fragment_id": fragment_id,
            "gloss": gloss,
        }
    )
