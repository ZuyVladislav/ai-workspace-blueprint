# Copy-Only Backup & Retention Policy (`copy-only-no-purge`)

When AI agents work across many heterogeneous folders, the single easiest catastrophic mistake is running a mirroring sync (`/MIR` in Robocopy or `--delete` in `rsync`) after an accidental deletion or a broken workspace migration.

This blueprint enforces four simple non-destructive rules:

## 1. Never Mirror/Purge Automated Backups
- **Windows (`robocopy`):** use `/E /XJ /COPY:DAT /DCOPY:DAT` — **never** `/MIR` or `/PURGE`.
- **Linux / macOS (`rsync`):** use `rsync -a --no-links` — **never** `--delete`.
- Always skip junctions/symlinks (`/XJ` or `--no-links`) so legacy links do not cause infinite recursion or duplicate gigabytes.

## 2. Isolate Sensitive Domains
Domains flagged with `"isolatedBackup": true` (for example, `Research/` or regulated work) are excluded from the standard backup destination and routed to a dedicated encrypted disk or target.

## 3. Bounded Diagnostics (No OOM)
Never inspect backup trees by loading recursive listings into memory (e.g., `@(Get-ChildItem ... -Recurse)` or `list(path.rglob('*'))`).
Diagnostics must:
- stream scalar counters only;
- skip reparse points / symlinks;
- enforce both an explicit **item cap** and a **wall-clock timeout**;
- return **fail-closed** when either limit is exceeded.

## 4. 365-Day Retention Before Deletion Review
Closed sections are copied into `Archive/<Department>/<Section>-<Timestamp>/` with an `ARCHIVE_RECEIPT.json` recording `retentionUntil` (`+365 days`) and `"automaticDeletion": false`. Nothing is deleted automatically.
