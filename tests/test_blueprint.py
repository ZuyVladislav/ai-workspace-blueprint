"""Unit tests for ai-workspace-blueprint (zero external dependencies)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from ai_workspace_blueprint.archive import archive_section
from ai_workspace_blueprint.cli import main as cli_main
from ai_workspace_blueprint.ledger import ActionLedger, ActionLedgerError
from ai_workspace_blueprint.scaffold import scaffold_workspace
from ai_workspace_blueprint.schema import OrgConfigError, load_org_config, validate_org_config
from ai_workspace_blueprint.validator import validate_workspace

REPO_ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_CONFIG = REPO_ROOT / "examples" / "solo-studio" / "workspace-org.json"


class BlueprintTests(unittest.TestCase):
    def test_example_config_is_valid(self) -> None:
        cfg = load_org_config(EXAMPLE_CONFIG)
        self.assertEqual(cfg["schemaVersion"], 1)
        self.assertEqual(len(cfg["departments"]), 4)

    def test_rejects_automatic_deletion(self) -> None:
        cfg = load_org_config(EXAMPLE_CONFIG)
        cfg["lifecycle"]["automaticDeletion"] = True
        with self.assertRaises(OrgConfigError):
            validate_org_config(cfg)

    def test_rejects_department_without_center(self) -> None:
        cfg = load_org_config(EXAMPLE_CONFIG)
        cfg["departments"][0]["sections"] = ["Directives"]
        with self.assertRaises(OrgConfigError):
            validate_org_config(cfg)

    def test_scaffold_and_validate_pass(self) -> None:
        cfg = load_org_config(EXAMPLE_CONFIG)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ws"
            res1 = scaffold_workspace(cfg, root)
            self.assertGreater(len(res1.created_files), 10)
            self.assertEqual(len(res1.skipped_files), 0)

            # Second run must be idempotent and skip existing files
            res2 = scaffold_workspace(cfg, root)
            self.assertEqual(len(res2.created_files), 0)
            self.assertEqual(len(res2.skipped_files), len(res1.created_files))

            report = validate_workspace(root)
            self.assertTrue(report.ok, f"Unexpected issues: {report.issues}")
            self.assertFalse(report.cap_reached)

    def test_validator_catches_context_budget_overflow(self) -> None:
        cfg = load_org_config(EXAMPLE_CONFIG)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ws"
            scaffold_workspace(cfg, root)
            ctx = root / "Product" / "Shared" / "CONTEXT.md"
            ctx.write_text("x" * 13000, encoding="utf-8")

            report = validate_workspace(root)
            self.assertFalse(report.ok)
            codes = {i.code for i in report.issues}
            self.assertIn("context_budget_exceeded", codes)

    def test_validator_catches_forbidden_secret_in_shared(self) -> None:
        cfg = load_org_config(EXAMPLE_CONFIG)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ws"
            scaffold_workspace(cfg, root)
            (root / "Infrastructure" / "Shared" / ".env").write_text("SECRET=1\n", encoding="utf-8")

            report = validate_workspace(root)
            self.assertFalse(report.ok)
            codes = {i.code for i in report.issues}
            self.assertIn("forbidden_artifact_in_shared", codes)

    def test_validator_fails_closed_on_item_cap(self) -> None:
        cfg = load_org_config(EXAMPLE_CONFIG)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ws"
            scaffold_workspace(cfg, root)
            shared = root / "Product" / "Shared"
            for i in range(12):
                (shared / f"note_{i}.md").write_text("ok\n", encoding="utf-8")

            report = validate_workspace(root, max_items=5)
            self.assertFalse(report.ok)
            self.assertTrue(report.cap_reached)
            codes = {i.code for i in report.issues}
            self.assertIn("scan_item_cap_fail_closed", codes)

    def test_archive_section_is_copy_only_with_retention_receipt(self) -> None:
        cfg = load_org_config(EXAMPLE_CONFIG)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ws"
            scaffold_workspace(cfg, root)
            marker = root / "Product" / "Mobile" / "notes.txt"
            marker.write_text("important deliverable\n", encoding="utf-8")

            receipt = archive_section(root, "Product", "Mobile", reason="v1_shipped")
            # Copy-only: original must still exist
            self.assertTrue(marker.is_file())
            self.assertTrue((receipt.destination / "notes.txt").is_file())
            self.assertFalse(receipt.automatic_deletion)
            data = json.loads(receipt.receipt_path.read_text(encoding="utf-8"))
            self.assertEqual(data["mode"], "copy-only-no-purge")
            self.assertEqual(data["retentionDays"], 365)
            self.assertFalse(data["automaticDeletion"])

            with self.assertRaises(ValueError):
                archive_section(root, "Product", "Center")

    def test_action_ledger_blocks_replay_and_marks_uncertain(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger_dir = Path(tmp).resolve() / "claims"
            ledger = ActionLedger(ledger_dir, session_id="sess-01", target_id="tab-42")

            self.assertIsNone(ledger.inspect("publish_release_v1"))
            rec = ledger.claim("publish_release_v1")
            self.assertEqual(rec.state, "claimed_do_not_replay")
            self.assertTrue(rec.path.is_file())

            with self.assertRaises(ActionLedgerError) as ctx:
                ledger.claim("publish_release_v1")
            self.assertEqual(ctx.exception.code, "action_already_claimed_no_retry")

            ledger.mark_uncertain("publish_release_v1", "socket_drop")
            with self.assertRaises(ActionLedgerError) as ctx2:
                ledger.claim("publish_release_v1")
            self.assertEqual(ctx2.exception.code, "action_outcome_uncertain_no_retry")

            # New ledger instance for same scope still blocks replay
            restarted = ActionLedger(ledger_dir, session_id="sess-01", target_id="tab-42")
            with self.assertRaises(ActionLedgerError):
                restarted.claim("publish_release_v1")

    def test_cli_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "cli-ws"
            self.assertEqual(cli_main(["init", "--config", str(EXAMPLE_CONFIG), "--root", str(root)]), 0)
            self.assertEqual(cli_main(["validate", "--root", str(root)]), 0)
            self.assertEqual(
                cli_main(["archive", "--root", str(root), "--dept", "Product", "--section", "QA"]), 0
            )
            claims = Path(tmp) / "claims"
            self.assertEqual(
                cli_main(
                    [
                        "ledger",
                        "claim",
                        "--dir",
                        str(claims),
                        "--session",
                        "s1",
                        "--target",
                        "t1",
                        "--intent",
                        "send_invoice_01",
                    ]
                ),
                0,
            )
            # Replay must return non-zero (fail-closed)
            self.assertNotEqual(
                cli_main(
                    [
                        "ledger",
                        "claim",
                        "--dir",
                        str(claims),
                        "--session",
                        "s1",
                        "--target",
                        "t1",
                        "--intent",
                        "send_invoice_01",
                    ]
                ),
                0,
            )


if __name__ == "__main__":
    unittest.main()
