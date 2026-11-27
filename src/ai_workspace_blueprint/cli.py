"""Command-line interface (`awb`) for AI Workspace Blueprint."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .archive import archive_section
from .ledger import ActionLedger, ActionLedgerError
from .scaffold import scaffold_workspace
from .schema import OrgConfigError, load_org_config
from .validator import validate_workspace


def _ensure_utf8_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def cmd_init(args: argparse.Namespace) -> int:
    cfg = load_org_config(Path(args.config))
    res = scaffold_workspace(cfg, Path(args.root), force=args.force)
    if args.json:
        print(
            json.dumps(
                {
                    "root": str(res.root),
                    "created_dirs": res.created_dirs,
                    "created_files": res.created_files,
                    "skipped_files": res.skipped_files,
                },
                indent=2,
            )
        )
    else:
        print(f"Initialized workspace at {res.root}")
        print(
            f"  dirs created: {len(res.created_dirs)}, "
            f"files created: {len(res.created_files)}, "
            f"files skipped: {len(res.skipped_files)}"
        )
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    report = validate_workspace(
        Path(args.root),
        config_path=Path(args.config) if args.config else None,
        max_items=args.max_items,
        timeout_seconds=args.timeout,
    )
    if args.json:
        print(
            json.dumps(
                {
                    "root": str(report.root),
                    "ok": report.ok,
                    "scanned_items": report.scanned_items,
                    "cap_reached": report.cap_reached,
                    "elapsed_ms": report.elapsed_ms,
                    "issues": [
                        {
                            "severity": i.severity,
                            "code": i.code,
                            "path": i.path,
                            "message": i.message,
                        }
                        for i in report.issues
                    ],
                },
                indent=2,
            )
        )
    else:
        status = "PASS" if report.ok else "FAIL"
        print(
            f"[{status}] {report.root} "
            f"(scanned={report.scanned_items}, elapsed={report.elapsed_ms}ms, issues={len(report.issues)})"
        )
        for i in report.issues:
            print(f"  - [{i.severity.upper()}] {i.code} ({i.path}): {i.message}")
    return 0 if report.ok else 1


def cmd_archive(args: argparse.Namespace) -> int:
    receipt = archive_section(
        Path(args.root),
        department_folder=args.dept,
        section_name=args.section,
        reason=args.reason,
    )
    print(f"Archived {receipt.department}/{receipt.section} -> {receipt.destination}")
    print(f"  retention_until: {receipt.retention_until} (automaticDeletion=false)")
    print(f"  receipt: {receipt.receipt_path}")
    return 0


def cmd_ledger(args: argparse.Namespace) -> int:
    ledger = ActionLedger(Path(args.dir).resolve(), args.session, args.target)
    if args.action == "claim":
        rec = ledger.claim(args.intent)
        print(f"CLAIMED {rec.intent} -> {rec.path} ({rec.state})")
        return 0
    if args.action == "uncertain":
        rec = ledger.mark_uncertain(args.intent, args.reason)
        print(f"UNCERTAIN {rec.intent} -> {rec.state}")
        return 0
    rec = ledger.inspect(args.intent)
    if rec is None:
        print(f"UNCLAIMED {args.intent}")
        return 0
    print(f"RECORDED {rec.intent}: state={rec.state} claimed_at={rec.claimed_at}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="awb",
        description="AI Workspace Blueprint — governed multi-domain layout, bounded validator, and idempotent ActionLedger.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Scaffold a governed workspace from workspace-org.json")
    p_init.add_argument("--config", required=True, help="Path to workspace-org.json")
    p_init.add_argument("--root", required=True, help="Target workspace root directory")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing template files")
    p_init.add_argument("--json", action="store_true", help="Output JSON report")
    p_init.set_defaults(func=cmd_init)

    p_val = sub.add_parser("validate", help="Validate workspace structure, context budgets, and hygiene")
    p_val.add_argument("--root", required=True, help="Workspace root directory")
    p_val.add_argument("--config", help="Optional path to workspace-org.json (defaults to <root>/workspace-org.json)")
    p_val.add_argument("--max-items", type=int, default=5000, help="Hard item cap for bounded scan (default: 5000)")
    p_val.add_argument("--timeout", type=float, default=10.0, help="Wall-clock timeout in seconds (default: 10)")
    p_val.add_argument("--json", action="store_true", help="Output JSON report")
    p_val.set_defaults(func=cmd_validate)

    p_arch = sub.add_parser("archive", help="Copy-only archive of a finished section with retention receipt")
    p_arch.add_argument("--root", required=True, help="Workspace root directory")
    p_arch.add_argument("--dept", required=True, help="Department folder name")
    p_arch.add_argument("--section", required=True, help="Section folder name")
    p_arch.add_argument("--reason", default="completed", help="Archival reason")
    p_arch.set_defaults(func=cmd_archive)

    p_led = sub.add_parser("ledger", help="Test or operate the fail-closed idempotent ActionLedger")
    p_led.add_argument("action", choices=["claim", "inspect", "uncertain"], help="Ledger operation")
    p_led.add_argument("--dir", required=True, help="Ledger storage directory")
    p_led.add_argument("--session", required=True, help="Agent session ID")
    p_led.add_argument("--target", required=True, help="Target resource / tab / endpoint ID")
    p_led.add_argument("--intent", required=True, help="Stable semantic intent key (e.g. publish_release_v1)")
    p_led.add_argument("--reason", default="transport_disconnect", help="Reason when marking uncertain")
    p_led.set_defaults(func=cmd_ledger)

    return parser


def main(argv: list[str] | None = None) -> int:
    _ensure_utf8_streams()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (OrgConfigError, ActionLedgerError, ValueError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
