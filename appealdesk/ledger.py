"""申诉台自己的追加式哈希链账本（结构与 ``reviewdesk.ledger`` 一致，路径独立）。"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from reviewdesk.hashing import canonical_hash

from .model import append_jsonl, read_jsonl, utc_now


class AppealLedger:
    def __init__(self, desk: Path):
        self.path = Path(desk) / "ledger.jsonl"

    def append(self, kind: str, payload: dict[str, Any], *, case_id: str | None = None) -> dict[str, Any]:
        records = read_jsonl(self.path)
        previous_hash = records[-1]["record_hash"] if records else "0" * 64
        seq = len(records) + 1
        record = {
            "seq": seq,
            "at": utc_now(),
            "case_id": case_id or payload.get("case_id") or "UNSCOPED",
            "kind": kind,
            "payload": payload,
            "prev_hash": previous_hash,
        }
        record["record_hash"] = canonical_hash({k: v for k, v in record.items() if k != "record_hash"})
        append_jsonl(self.path, record)
        return record

    def records(self) -> list[dict[str, Any]]:
        return read_jsonl(self.path)

    def verify_chain(self) -> dict[str, Any]:
        records = self.records()
        previous = "0" * 64
        for record in records:
            if record.get("prev_hash") != previous:
                return {"ok": False, "reason": f"prev hash mismatch at seq {record.get('seq')}"}
            stored = record.pop("record_hash")
            actual = canonical_hash(record)
            record["record_hash"] = stored
            if stored != actual:
                return {"ok": False, "reason": f"record hash mismatch at seq {record.get('seq')}"}
            previous = stored
        return {"ok": True, "records": len(records), "head": previous}
