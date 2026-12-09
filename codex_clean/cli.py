"""Zero-dependency CLI entrypoint for codex-clean (Python edition)."""
from __future__ import annotations

import argparse
import json
import sys
from typing import Sequence

from . import __version__
from .core import apply_codex_reset, scan_codex_environment, undo_codex_reset


def _print_scan(res: dict) -> None:
    print(f"codex-clean v{__version__} — OpenAI Codex Local Diagnostic Scan (100% offline)")
    print(f"Codex dir : {res.get('codex_dir')}")
    print(f"Status    : {'CLEAN (official defaults)' if res.get('clean') else 'HIJACK / RELAY OVERRIDES DETECTED'}")
    print(f"Fixable   : {res.get('fixable_count', 0)} | Warnings: {res.get('warning_count', 0)}")
    findings = res.get("findings") or []
    if findings:
        print("\nFindings:")
        for item in findings:
            sev = str(item.get("severity", "info")).upper()
            title = item.get("title") or item.get("target") or "item"
            detail = item.get("detail") or ""
            print(f"  [{sev}] {title}: {detail}")
    elif res.get("clean"):
        print("\nNo third-party relay overrides found. Official Codex login is ready.")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="codex-clean",
        description="One-click diagnostic & restore tool for OpenAI Codex (Desktop App, VS Code & CLI).",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--scan", action="store_true", help="Read-only diagnostic scan (default)")
    mode.add_argument("--reset", action="store_true", help="Backup & surgically remove relay overrides (preserves MCP & projects)")
    mode.add_argument("--full", action="store_true", help="Backup & full reset of config.toml and auth.json")
    mode.add_argument("--undo", action="store_true", help="Restore the most recent backup")
    parser.add_argument("--json", action="store_true", help="Output JSON report")
    parser.add_argument("--version", action="version", version=f"codex-clean {__version__}")

    args = parser.parse_args(argv)

    if args.undo:
        res = undo_codex_reset()
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            if res.get("restored"):
                print(f"Restored backup from: {res.get('backup_dir')}")
            else:
                print(res.get("message") or "No backup found to restore.")
        return 0 if res.get("restored") else 1

    if args.reset or args.full:
        res = apply_codex_reset(full_reset=bool(args.full))
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            if res.get("changed"):
                print(f"Official Codex config restored! Backup saved to: {res.get('backup_dir')}")
                print("Quit and reopen Codex Desktop App / VS Code, then sign in with ChatGPT.")
            else:
                print("Already clean — no changes needed.")
        return 0

    res = scan_codex_environment()
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        _print_scan(res)
    return 0


if __name__ == "__main__":
    sys.exit(main())
