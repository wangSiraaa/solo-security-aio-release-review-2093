"""改卷结果同步渠道：本地 loopback HTTP 摄入服务 + 客户端 + 断网发件箱。

方案一的外校教师脱网完成改卷，恢复线路后用本渠道交件。断联演练用真实
ThreadingHTTPServer：停服即"线路中断"（客户端得到 ConnectionRefused），
重启即恢复；发件箱按 grade_id 幂等重投，服务端/摄入层双重去重。

``GET /extract/<word>`` 同时充当方案二"每次在线取得现行抽取结果"的对照探针：
断网时它和交件一样不可用——可直观对照方案二下月底急申诉只能等待。
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

from .booklet import (
    AssignmentError,
    DuplicateGradeError,
    RecusedGraderError,
    ingest_grade,
)
from .model import append_jsonl, read_jsonl, write_json


class NetworkUnavailable(Exception):
    pass


class SyncContext:
    def __init__(self, desk: Path, case_dir: Path, state_dir: Path, extract_index: dict[str, dict[str, Any]]):
        self.desk = Path(desk)
        self.case_dir = Path(case_dir)
        self.state_dir = Path(state_dir)
        self.extract_index = extract_index


def make_handler(ctx: SyncContext) -> type[BaseHTTPRequestHandler]:
    class SyncHandler(BaseHTTPRequestHandler):
        def _send(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt: str, *args: Any) -> None:  # 安静
            return

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/health":
                self._send(200, {"ok": True, "service": "blind-seat-grade-sync"})
                return
            if self.path.startswith("/extract/"):
                word = self.path.rsplit("/", 1)[-1]
                extract = ctx.extract_index.get(word)
                if extract is None:
                    self._send(404, {"ok": False, "error": f"no pinned extraction for word {word}"})
                else:
                    self._send(200, {"ok": True, "source": "online-extraction-service", **extract})
                return
            self._send(404, {"ok": False, "error": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            if self.path != "/intake/grade":
                self._send(404, {"ok": False, "error": "not found"})
                return
            length = int(self.headers.get("Content-Length", "0"))
            try:
                grade = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            except json.JSONDecodeError as exc:
                self._send(400, {"ok": False, "error_code": "BAD_JSON", "error": str(exc)})
                return
            try:
                row = ingest_grade(ctx.case_dir, grade, state_dir=ctx.state_dir)
            except DuplicateGradeError as exc:
                self._send(200, {"ok": True, "duplicate": True, "grade_id": grade.get("grade_id"),
                                 "anon_no": grade.get("anon_no"), "message": str(exc)})
                return
            except RecusedGraderError as exc:
                self._send(403, {"ok": False, "error_code": "GRADER_RECUSED", "error": str(exc)})
                return
            except AssignmentError as exc:
                self._send(403, {"ok": False, "error_code": "ASSIGNMENT_INVALID", "error": str(exc)})
                return
            except Exception as exc:  # pragma: no cover - 防御
                self._send(500, {"ok": False, "error_code": "INTERNAL", "error": str(exc)})
                return
            self._send(202, {"ok": True, "duplicate": False, "received_grade_id": row["grade_id"],
                             "intake_seq": row["intake_seq"]})

    return SyncHandler


def start_server(ctx: SyncContext, host: str = "127.0.0.1", port: int = 0) -> tuple[ThreadingHTTPServer, str]:
    server = ThreadingHTTPServer((host, port), make_handler(ctx))
    actual_port = server.server_address[1]
    thread = __import__("threading").Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://{host}:{actual_port}"


def stop_server(server: ThreadingHTTPServer) -> None:
    server.shutdown()
    server.server_close()


class HttpSyncClient:
    def __init__(self, base_url: str, timeout: float = 5.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            self.base_url + path, data=data, method=method,
            headers={"Content-Type": "application/json; charset=utf-8"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            try:
                return json.loads(body)
            except Exception:
                return {"ok": False, "http_status": exc.code, "error": body}
        except (urllib.error.URLError, ConnectionError, OSError) as exc:
            raise NetworkUnavailable(str(exc)) from exc

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health")

    def submit_grade(self, grade: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/intake/grade", grade)

    def fetch_extract(self, word: str) -> dict[str, Any]:
        return self._request("GET", f"/extract/{word}")


class Outbox:
    """断网期间的本地发件箱：每条改卷一个幂等条目。"""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def add(self, grade: dict[str, Any]) -> dict[str, Any]:
        record = {"outbox_id": f"OUT-{grade['grade_id']}", "grade_id": grade["grade_id"],
                  "anon_no": grade["anon_no"], "payload": grade, "status": "pending",
                  "attempts": 0, "last_error": None, "created_at": _now()}
        append_jsonl(self.path, record)
        return record

    def records(self) -> list[dict[str, Any]]:
        return read_jsonl(self.path)

    def _rewrite(self, records: list[dict[str, Any]]) -> None:
        self.path.write_text(
            "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records),
            encoding="utf-8",
        )

    def flush(self, client: HttpSyncClient, *, on_event: Callable[[str, dict[str, Any]], None] | None = None) -> dict[str, Any]:
        records = self.records()
        delivered: list[str] = []
        rejected: list[dict[str, Any]] = []
        pending: list[str] = []
        network_down = False
        for record in records:
            if record["status"] == "delivered":
                delivered.append(record["grade_id"])
                continue
            record["attempts"] += 1
            try:
                response = client.submit_grade(record["payload"])
            except NetworkUnavailable as exc:
                record["status"] = "pending"
                record["last_error"] = f"NETWORK_UNAVAILABLE: {exc}"
                pending.append(record["grade_id"])
                network_down = True
                if on_event:
                    on_event("network_unavailable", {"grade_id": record["grade_id"], "error": record["last_error"]})
                break  # 线路中断：后续条目继续排队，等恢复后再 flush
            if response.get("ok"):
                record["status"] = "delivered"
                record["last_response"] = response
                delivered.append(record["grade_id"])
                if on_event:
                    on_event("delivered", {"grade_id": record["grade_id"], "response": response})
            else:
                record["status"] = "rejected"
                record["last_error"] = json.dumps(response, ensure_ascii=False)
                rejected.append({"grade_id": record["grade_id"], "response": response})
                if on_event:
                    on_event("rejected", {"grade_id": record["grade_id"], "response": response})
        self._rewrite(records)
        return {"delivered": delivered, "pending": pending, "rejected": rejected, "network_down": network_down}


def _now() -> str:
    from .model import utc_now

    return utc_now()
