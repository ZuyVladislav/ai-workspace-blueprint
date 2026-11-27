"""Atomic, filesystem-backed idempotent ActionLedger (fail-closed, no replay)."""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

INTENT_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,99}$")


class ActionLedgerError(RuntimeError):
    """Base error for fail-closed ledger rejections."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code


@dataclass(frozen=True)
class ClaimRecord:
    version: int
    scope: str
    intent: str
    state: str
    claimed_at: str
    path: Path


class ActionLedger:
    """One immutable claim file per (scope, intent) using O_CREAT | O_EXCL + fsync.

    Prevents AI agents from executing side-effecting UI/API actions twice after a
    disconnect, timeout, or session restart. Claims are never automatically deleted.
    """

    def __init__(self, directory: Path, session_id: str, target_id: str) -> None:
        if not directory.is_absolute():
            raise ValueError("ActionLedger requires an explicit absolute directory path")
        if not session_id.strip() or not target_id.strip():
            raise ValueError("session_id and target_id must be non-empty")
        self.directory = directory
        self.scope = hashlib.sha256(
            json.dumps([session_id, target_id], separators=(",", ":")).encode("utf-8")
        ).hexdigest()

    def _claim_path(self, intent_key: str) -> Path:
        if not isinstance(intent_key, str) or not INTENT_KEY_RE.match(intent_key):
            raise ValueError(
                f"Stable semantic intent key required (pattern {INTENT_KEY_RE.pattern})"
            )
        digest = hashlib.sha256(
            json.dumps([self.scope, intent_key], separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        return self.directory / f"{digest}.json"

    def claim(self, intent_key: str) -> ClaimRecord:
        """Atomically claim an intent key or fail closed if already claimed."""
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self._claim_path(intent_key)
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
        try:
            fd = os.open(str(path), flags, 0o600)
        except FileExistsError as exc:
            existing = self.inspect(intent_key)
            state = existing.state if existing else "claimed_do_not_replay"
            code = (
                "action_outcome_uncertain_no_retry"
                if state == "outcome_uncertain_no_retry"
                else "action_already_claimed_no_retry"
            )
            raise ActionLedgerError(
                code,
                f"Intent '{intent_key}' is already recorded ({state}). Verify state instead of replaying.",
            ) from exc

        now = datetime.now(timezone.utc).isoformat()
        payload = {
            "version": 1,
            "scope": self.scope,
            "intent": intent_key,
            "state": "claimed_do_not_replay",
            "claimed_at": now,
        }
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
        except Exception:
            raise

        return ClaimRecord(
            version=1,
            scope=self.scope,
            intent=intent_key,
            state="claimed_do_not_replay",
            claimed_at=now,
            path=path,
        )

    def mark_uncertain(self, intent_key: str, reason: str) -> ClaimRecord:
        """Mark an existing claim as outcome_uncertain_no_retry after a disconnect."""
        path = self._claim_path(intent_key)
        if not path.is_file():
            raise ActionLedgerError(
                "claim_missing",
                f"Cannot mark '{intent_key}' uncertain before it is claimed",
            )
        data = json.loads(path.read_text(encoding="utf-8"))
        data["state"] = "outcome_uncertain_no_retry"
        data["uncertain_reason"] = reason[:240]
        data["updated_at"] = datetime.now(timezone.utc).isoformat()
        tmp = path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
        return ClaimRecord(
            version=data["version"],
            scope=data["scope"],
            intent=data["intent"],
            state=data["state"],
            claimed_at=data["claimed_at"],
            path=path,
        )

    def inspect(self, intent_key: str) -> ClaimRecord | None:
        path = self._claim_path(intent_key)
        if not path.is_file():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        return ClaimRecord(
            version=int(data.get("version", 1)),
            scope=str(data.get("scope", "")),
            intent=str(data.get("intent", intent_key)),
            state=str(data.get("state", "claimed_do_not_replay")),
            claimed_at=str(data.get("claimed_at", "")),
            path=path,
        )
