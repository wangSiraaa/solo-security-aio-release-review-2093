"""盲改席申诉演练台命令行。

用法：
  python3 -m appealdesk.cli bootstrap      # 生成虚构世界/装包/交叉核对/密钥
  python3 -m appealdesk.cli all            # bootstrap + 完整四场景演练
  python3 -m appealdesk.cli drill          # 只重跑演练（素材须已 bootstrap）
  python3 -m appealdesk.cli verify         # 从磁盘独立复核全部关键证据
  python3 -m appealdesk.cli redeem --slip CORR-SLIP-20261203-001 --teacher T-XG-01 [--name 周砚秋]
  python3 -m appealdesk.cli external-view --anon ANON-0003
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .model import DEFAULT_DESK, read_json
from .sealing import SeatSeal
from .vault import RedemptionError, redeem as redeem_slip


def _print(payload: object) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))


def cmd_bootstrap(args: argparse.Namespace) -> int:
    from .world import bootstrap_desk

    result = bootstrap_desk(args.desk)
    _print(result)
    return 0


def cmd_drill(args: argparse.Namespace) -> int:
    from .drill import run_all

    report = run_all(args.desk)
    summary = {
        "ok": report["ok"],
        "assertions_passed": sum(1 for a in report["assertions"] if a["passed"]),
        "assertions_total": len(report["assertions"]),
        "scenarios": {k: v["status"] for k, v in report["scenarios"].items()},
        "report_json": str(Path(args.desk) / "reports" / "appeal-drill-report.json"),
        "report_md": str(Path(args.desk) / "reports" / "appeal-drill-report.md"),
    }
    _print(summary)
    return 0 if report["ok"] else 1


def cmd_all(args: argparse.Namespace) -> int:
    from .world import bootstrap_desk
    from .drill import run_all

    boot = bootstrap_desk(args.desk)
    report = run_all(args.desk)
    _print({"bootstrap": boot,
            "ok": report["ok"],
            "assertions_passed": sum(1 for a in report["assertions"] if a["passed"]),
            "assertions_total": len(report["assertions"]),
            "scenarios": {k: v["status"] for k, v in report["scenarios"].items()},
            "report_md": str(Path(args.desk) / "reports" / "appeal-drill-report.md")})
    return 0 if report["ok"] else 1


def cmd_redeem(args: argparse.Namespace) -> int:
    try:
        receipt = redeem_slip(args.desk, slip_id=args.slip,
                              redeemer_teacher_id=args.teacher, redeemer_name=args.name)
    except RedemptionError as exc:
        _print({"ok": False, "error_code": exc.code, "error": str(exc)})
        return 2
    _print({"ok": True, "receipt": receipt})
    return 0


def cmd_external_view(args: argparse.Namespace) -> int:
    path = Path(args.desk) / "exports" / f"external-view-{args.anon}.md"
    if not path.exists():
        print(f"missing view: {path}", file=sys.stderr)
        return 2
    print(path.read_text(encoding="utf-8"))
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    desk = Path(args.desk)
    checks: list[dict[str, object]] = []

    def check(name: str, ok: bool, detail: object = None) -> None:
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    report_path = desk / "reports" / "appeal-drill-report.json"
    report = read_json(report_path) if report_path.exists() else None
    check("report exists", report is not None)
    if report:
        failed = [a["name"] for a in report["assertions"] if not a["passed"]]
        check("report all assertions passed", report["ok"] and not failed, failed)

    from .ledger import AppealLedger

    chain = AppealLedger(desk).verify_chain()
    check("appeal hash chain valid", chain["ok"], chain)

    seal = SeatSeal(desk)
    slip_files = sorted((desk / "cases").glob("*/slip.json")) if (desk / "cases").exists() else []
    slip_results = []
    for path in slip_files:
        doc = read_json(path)
        verified = seal.verify(doc)
        slip_results.append({"slip_id": doc.get("slip_id"), "signature_ok": verified["ok"]})
    check("all correction slips signatures valid", bool(slip_files) and all(s["signature_ok"] for s in slip_results),
          slip_results)

    redemptions = []
    log_path = desk / "vault" / "redemptions.jsonl"
    if log_path.exists():
        for line in log_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                redemptions.append(json.loads(line))
    check("exactly two redemptions recorded", len(redemptions) == 2,
          [r["slip_id"] for r in redemptions])
    for receipt in redemptions:
        exam_path = desk / "exams" / f"{receipt['landing']['exam_id']}.json"
        exam = read_json(exam_path)
        student = exam["student_current_scores"].get(receipt["landing"]["student_id"])
        expected_total = receipt["landing"]["score"]["total_after"]
        check(f"landing total persisted {receipt['slip_id']}",
              student is not None and student["total"] == expected_total,
              {"student_total": student and student["total"], "expected": expected_total})

    audit_path = desk / "exports" / "external-visibility-audit.json"
    if audit_path.exists():
        audit = read_json(audit_path)
        check("external visibility audit ok", audit["ok"],
              {"packets": audit["packet_count"],
               "hits": [h for p in audit["packets"] for h in p["forbidden_hits"]]})
    else:
        check("external visibility audit exists", False)

    # S2/S3 不得有订正联；S3 不得有 grades。
    s2 = desk / "cases" / "S2-ENV-SWAP"
    s3 = desk / "cases" / "S3-RECUSAL-GATE"
    check("S2 has no slip", not (s2 / "slip.json").exists())
    check("S3 has no slip", not (s3 / "slip.json").exists())
    check("S3 has no grade ledger", not (s3 / "batch" / "grades.jsonl").exists())

    ok = all(c["ok"] for c in checks)
    _print({"ok": ok, "checks": checks})
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="appealdesk", description="盲改席课堂改卷申诉演练台")
    parser.add_argument("--desk", default=str(DEFAULT_DESK), help="演练数据根目录（默认 /workspace/appeal-desk）")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("bootstrap", help="生成虚构世界与装包素材").set_defaults(func=cmd_bootstrap)
    sub.add_parser("all", help="bootstrap 并运行完整演练").set_defaults(func=cmd_all)
    sub.add_parser("drill", help="运行四场景演练（素材需已存在）").set_defaults(func=cmd_drill)
    sub.add_parser("verify", help="从磁盘独立复核证据链").set_defaults(func=cmd_verify)

    redeem = sub.add_parser("redeem", help="本馆兑现入口：原教师凭订正联查回并落成绩")
    redeem.add_argument("--slip", required=True)
    redeem.add_argument("--teacher", required=True, help="兑现教师工号（必须是该考试原阅卷教师）")
    redeem.add_argument("--name", default=None)
    redeem.set_defaults(func=cmd_redeem)

    view = sub.add_parser("external-view", help="打印外校教师可见的匿名件样例")
    view.add_argument("--anon", required=True)
    view.set_defaults(func=cmd_external_view)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
