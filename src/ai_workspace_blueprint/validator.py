"""Resource-safe, bounded workspace validator (fail-closed on caps and violations)."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .schema import load_org_config

FORBIDDEN_IN_SHARED = {".env", "id_rsa", "id_ed25519"}
FORBIDDEN_SUFFIXES = (".pem", ".key", ".sqlite", ".sqlite3", ".jsonl")


@dataclass
class ValidationIssue:
    severity: str  # "error" | "warning"
    code: str
    path: str
    message: str


@dataclass
class ValidationReport:
    root: Path
    ok: bool
    scanned_items: int
    cap_reached: bool
    elapsed_ms: int
    issues: list[ValidationIssue] = field(default_factory=list)


def _bounded_scan_shared(
    shared_dir: Path, max_items: int, deadline: float, root: Path
) -> tuple[int, bool, list[ValidationIssue]]:
    """Stream directory entries with strict item cap, timeout, and no symlink following."""
    scanned = 0
    cap_reached = False
    issues: list[ValidationIssue] = []

    stack = [shared_dir]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                for entry in it:
                    if time.monotonic() > deadline:
                        cap_reached = True
                        issues.append(
                            ValidationIssue(
                                "error",
                                "scan_timeout_fail_closed",
                                shared_dir.relative_to(root).as_posix(),
                                "Bounded scan exceeded wall-clock timeout (fail-closed)",
                            )
                        )
                        return scanned, cap_reached, issues
                    if scanned >= max_items:
                        cap_reached = True
                        issues.append(
                            ValidationIssue(
                                "error",
                                "scan_item_cap_fail_closed",
                                shared_dir.relative_to(root).as_posix(),
                                f"Bounded scan hit max_items={max_items} cap (fail-closed)",
                            )
                        )
                        return scanned, cap_reached, issues

                    scanned += 1
                    # Never follow symlinks / Windows junctions during diagnostics
                    if entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        stack.append(Path(entry.path))
                        continue

                    name_lower = entry.name.lower()
                    rel = Path(entry.path).relative_to(root).as_posix()
                    if name_lower in FORBIDDEN_IN_SHARED or name_lower.endswith(FORBIDDEN_SUFFIXES):
                        issues.append(
                            ValidationIssue(
                                "error",
                                "forbidden_artifact_in_shared",
                                rel,
                                f"Shared/ must not contain secrets, raw databases, or session transcripts ({entry.name})",
                            )
                        )
        except OSError as exc:
            issues.append(
                ValidationIssue(
                    "error",
                    "scan_io_error",
                    current.relative_to(root).as_posix(),
                    f"Unable to read directory: {exc}",
                )
            )
    return scanned, cap_reached, issues


def validate_workspace(
    root: Path,
    config_path: Path | None = None,
    max_items: int = 5000,
    timeout_seconds: float = 10.0,
) -> ValidationReport:
    start = time.monotonic()
    deadline = start + timeout_seconds
    root = root.resolve()
    cfg_file = config_path.resolve() if config_path else (root / "workspace-org.json")

    issues: list[ValidationIssue] = []
    cfg: dict[str, Any] = load_org_config(cfg_file)
    budget = int(cfg["governance"]["contextBudgetBytes"])
    total_scanned = 0
    cap_reached = False

    if not (root / "Archive").is_dir():
        issues.append(
            ValidationIssue("warning", "missing_archive_dir", "Archive", "Archive/ directory is missing")
        )

    for dept in cfg["departments"]:
        folder = dept["folder"]
        droot = root / folder
        if not droot.is_dir():
            issues.append(
                ValidationIssue("error", "missing_department_dir", folder, f"Department folder missing: {folder}")
            )
            continue

        for required_file in ("DEPARTMENT.md", "AGENTS.md"):
            fpath = droot / required_file
            if not fpath.is_file():
                issues.append(
                    ValidationIssue(
                        "error",
                        "missing_governance_file",
                        f"{folder}/{required_file}",
                        f"Required governance file missing: {required_file}",
                    )
                )

        shared = droot / "Shared"
        ctx = shared / "CONTEXT.md"
        if not shared.is_dir():
            issues.append(
                ValidationIssue("error", "missing_shared_dir", f"{folder}/Shared", "Shared/ directory is missing")
            )
        else:
            if not ctx.is_file():
                issues.append(
                    ValidationIssue(
                        "error",
                        "missing_context_file",
                        f"{folder}/Shared/CONTEXT.md",
                        "Shared/CONTEXT.md is missing",
                    )
                )
            else:
                size = ctx.stat().st_size
                if size > budget:
                    issues.append(
                        ValidationIssue(
                            "error",
                            "context_budget_exceeded",
                            f"{folder}/Shared/CONTEXT.md",
                            f"CONTEXT.md is {size} bytes, exceeding budget of {budget} bytes",
                        )
                    )
                elif size == 0:
                    issues.append(
                        ValidationIssue(
                            "warning",
                            "empty_context_file",
                            f"{folder}/Shared/CONTEXT.md",
                            "CONTEXT.md is empty",
                        )
                    )

            remaining = max(0, max_items - total_scanned)
            sc, cap, sh_issues = _bounded_scan_shared(shared, remaining, deadline, root)
            total_scanned += sc
            issues.extend(sh_issues)
            if cap:
                cap_reached = True
                break

        for section in dept["sections"]:
            sdir = droot / section
            if not sdir.is_dir():
                issues.append(
                    ValidationIssue(
                        "error",
                        "missing_section_dir",
                        f"{folder}/{section}",
                        f"Section directory missing: {folder}/{section}",
                    )
                )

    elapsed_ms = int((time.monotonic() - start) * 1000)
    has_errors = any(i.severity == "error" for i in issues)
    return ValidationReport(
        root=root,
        ok=not has_errors,
        scanned_items=total_scanned,
        cap_reached=cap_reached,
        elapsed_ms=elapsed_ms,
        issues=issues,
    )
