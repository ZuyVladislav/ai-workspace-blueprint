"""Non-destructive section archiving with explicit retention metadata (no auto-deletion)."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .schema import load_org_config


@dataclass(frozen=True)
class ArchiveReceipt:
    department: str
    section: str
    source: Path
    destination: Path
    archived_at: str
    retention_until: str
    automatic_deletion: bool
    receipt_path: Path


def archive_section(
    root: Path,
    department_folder: str,
    section_name: str,
    reason: str = "completed",
) -> ArchiveReceipt:
    """Copy a completed section into Archive/ with a 365-day retention receipt.

    Follows copy-only-no-purge semantics: never deletes source files automatically.
    """
    root = root.resolve()
    cfg = load_org_config(root / "workspace-org.json")
    retention_days = int(cfg["lifecycle"]["retentionDays"])

    if section_name.lower() == "center":
        raise ValueError("Refusing to archive department Center")

    src = root / department_folder / section_name
    if not src.is_dir():
        raise FileNotFoundError(f"Section directory not found: {src}")

    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y%m%d-%H%M%S")
    dest = root / "Archive" / department_folder / f"{section_name}-{stamp}"
    dest.parent.mkdir(parents=True, exist_ok=True)

    # Copy-only (preserve symlinks as links, never delete original without explicit operator action)
    shutil.copytree(src, dest, symlinks=True)

    retention_until = (now + timedelta(days=retention_days)).isoformat()
    receipt_data = {
        "schemaVersion": 1,
        "department": department_folder,
        "section": section_name,
        "reason": reason,
        "mode": "copy-only-no-purge",
        "archivedAt": now.isoformat(),
        "retentionDays": retention_days,
        "retentionUntil": retention_until,
        "automaticDeletion": False,
        "sourcePath": src.relative_to(root).as_posix(),
        "archivePath": dest.relative_to(root).as_posix(),
    }
    receipt_path = dest / "ARCHIVE_RECEIPT.json"
    receipt_path.write_text(json.dumps(receipt_data, indent=2) + "\n", encoding="utf-8")

    return ArchiveReceipt(
        department=department_folder,
        section=section_name,
        source=src,
        destination=dest,
        archived_at=now.isoformat(),
        retention_until=retention_until,
        automatic_deletion=False,
        receipt_path=receipt_path,
    )
