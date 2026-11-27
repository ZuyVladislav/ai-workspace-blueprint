"""Schema validation for workspace-org.json without external dependencies."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

CODE_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,31}$")
FOLDER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{1,39}$")


class OrgConfigError(ValueError):
    """Raised when workspace-org.json violates the blueprint contract."""


def load_org_config(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise OrgConfigError(f"Config file not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise OrgConfigError(f"Invalid JSON in {path}: {exc}") from exc
    validate_org_config(data)
    return data


def validate_org_config(data: Any) -> list[str]:
    """Validate structure and governance invariants. Raises OrgConfigError on error."""
    errors: list[str] = []
    if not isinstance(data, dict):
        raise OrgConfigError("Root config must be a JSON object")

    if data.get("schemaVersion") != 1:
        errors.append("schemaVersion must equal 1")

    org = data.get("organization")
    if not isinstance(org, str) or not (2 <= len(org.strip()) <= 80):
        errors.append("organization must be a non-empty string (2..80 chars)")

    lifecycle = data.get("lifecycle")
    if not isinstance(lifecycle, dict):
        errors.append("lifecycle section is required")
    else:
        if not isinstance(lifecycle.get("archiveAfterCompletion"), bool):
            errors.append("lifecycle.archiveAfterCompletion must be boolean")
        ret = lifecycle.get("retentionDays")
        if not isinstance(ret, int) or isinstance(ret, bool) or not (30 <= ret <= 3650):
            errors.append("lifecycle.retentionDays must be an integer between 30 and 3650")
        if lifecycle.get("automaticDeletion") is not False:
            errors.append("lifecycle.automaticDeletion must be false (no unattended deletion)")

    gov = data.get("governance")
    if not isinstance(gov, dict):
        errors.append("governance section is required")
    else:
        budget = gov.get("contextBudgetBytes")
        if not isinstance(budget, int) or isinstance(budget, bool) or not (1024 <= budget <= 65536):
            errors.append("governance.contextBudgetBytes must be 1024..65536")
        hops = gov.get("maxHops")
        if not isinstance(hops, int) or isinstance(hops, bool) or not (1 <= hops <= 3):
            errors.append("governance.maxHops must be 1..3")
        wake = gov.get("maxWakeChars")
        if not isinstance(wake, int) or isinstance(wake, bool) or not (500 <= wake <= 8000):
            errors.append("governance.maxWakeChars must be 500..8000")
        if gov.get("wakeProtocol") not in ("pull-final", "queue-only"):
            errors.append("governance.wakeProtocol must be 'pull-final' or 'queue-only'")
        if gov.get("backupMode") != "copy-only-no-purge":
            errors.append("governance.backupMode must be 'copy-only-no-purge'")

    depts = data.get("departments")
    if not isinstance(depts, list) or not depts:
        errors.append("departments must be a non-empty list")
    else:
        seen_codes: set[str] = set()
        seen_folders: set[str] = set()
        for idx, dept in enumerate(depts):
            prefix = f"departments[{idx}]"
            if not isinstance(dept, dict):
                errors.append(f"{prefix} must be an object")
                continue
            code = dept.get("code", "")
            folder = dept.get("folder", "")
            sections = dept.get("sections", [])
            if not isinstance(code, str) or not CODE_RE.match(code):
                errors.append(f"{prefix}.code '{code}' must match {CODE_RE.pattern}")
            elif code in seen_codes:
                errors.append(f"duplicate department code: '{code}'")
            else:
                seen_codes.add(code)

            if not isinstance(folder, str) or not FOLDER_RE.match(folder):
                errors.append(f"{prefix}.folder '{folder}' must match {FOLDER_RE.pattern}")
            elif folder.lower() in seen_folders:
                errors.append(f"duplicate department folder: '{folder}'")
            else:
                seen_folders.add(folder.lower())

            if not isinstance(dept.get("mandate"), str) or len(dept["mandate"].strip()) < 5:
                errors.append(f"{prefix}.mandate must be at least 5 characters")

            if not isinstance(sections, list) or not sections:
                errors.append(f"{prefix}.sections must be a non-empty list")
            else:
                seen_sec: set[str] = set()
                for sec in sections:
                    if not isinstance(sec, str) or not FOLDER_RE.match(sec):
                        errors.append(f"{prefix}.sections entry '{sec}' has invalid name")
                    elif sec.lower() in seen_sec:
                        errors.append(f"{prefix}.sections has duplicate '{sec}'")
                    else:
                        seen_sec.add(sec.lower())
                if "center" not in seen_sec:
                    errors.append(f"{prefix}.sections must include 'Center'")

    if errors:
        raise OrgConfigError("; ".join(errors))
    return []
