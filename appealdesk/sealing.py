"""盲改席席位 Ed25519 虚构签章（复用仓库既有的 openssl 原语，密钥独立）。

与 ``reviewdesk.seals`` 的区别：密钥放在 ``appeal-desk/seat-keys/``，代表
盲改席本馆席位；既有发布背书仍由 ``review-desk`` 的发布公钥验证，两套信任
域互不混用。
"""
from __future__ import annotations

import base64
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from reviewdesk.hashing import canonical_json, sha256_file

KEY_ID = "fictional-blind-seat-ed25519-2026Q4"


class SeatSeal:
    def __init__(self, desk: Path):
        self.key_dir = Path(desk) / "seat-keys"
        self.private_key = self.key_dir / "seat-ed25519.key.pem"
        self.public_key = self.key_dir / "seat-ed25519.pub.pem"

    def ensure_keypair(self) -> None:
        self.key_dir.mkdir(parents=True, exist_ok=True)
        if self.private_key.exists() and self.public_key.exists():
            return
        subprocess.run(
            ["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(self.private_key)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.private_key.chmod(0o600)
        subprocess.run(
            ["openssl", "pkey", "-in", str(self.private_key), "-pubout", "-out", str(self.public_key)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def _sign(self, data: bytes) -> str:
        self.ensure_keypair()
        with tempfile.TemporaryDirectory() as tmp:
            payload_path = Path(tmp) / "payload"
            payload_path.write_bytes(data)
            proc = subprocess.run(
                ["openssl", "pkeyutl", "-sign", "-inkey", str(self.private_key),
                 "-rawin", "-in", str(payload_path)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True,
            )
        return base64.b64encode(proc.stdout).decode("ascii")

    def sign_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        sealed = dict(payload)
        sealed["key_id"] = KEY_ID
        sealed["signature_algorithm"] = "Ed25519"
        sealed["signature"] = self._sign(canonical_json(sealed))
        return sealed

    def verify(self, sealed: dict[str, Any]) -> dict[str, Any]:
        signature = sealed.get("signature")
        if not signature:
            return {"ok": False, "reason": "missing signature"}
        unsigned = {k: v for k, v in sealed.items() if k != "signature"}
        signature_bytes = base64.b64decode(signature)
        with tempfile.TemporaryDirectory() as tmp:
            payload_path = Path(tmp) / "payload"
            sig_path = Path(tmp) / "signature"
            payload_path.write_bytes(canonical_json(unsigned))
            sig_path.write_bytes(signature_bytes)
            proc = subprocess.run(
                ["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", str(self.public_key),
                 "-rawin", "-in", str(payload_path), "-sigfile", str(sig_path)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
        return {"ok": proc.returncode == 0, "key_id": sealed.get("key_id")}

    def public_key_sha256(self) -> str:
        self.ensure_keypair()
        return sha256_file(self.public_key)
