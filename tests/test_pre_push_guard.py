"""Tests for the fail-closed AI-agent global pre-push guard."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
GUARD_PATH = REPO_ROOT / "patterns" / "git-hooks" / "pre_push_guard.py"

SPEC = importlib.util.spec_from_file_location("pre_push_guard", GUARD_PATH)
assert SPEC is not None and SPEC.loader is not None
GUARD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GUARD)


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    return res.stdout.strip()


def _make_diverged_repo(root: Path) -> tuple[Path, str, str]:
    repo = root / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.com")

    (repo / "a.txt").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "a.txt")
    _git(repo, "commit", "-m", "base")
    base_sha = _git(repo, "rev-parse", "HEAD")

    _git(repo, "checkout", "-b", "side")
    (repo / "b.txt").write_text("side\n", encoding="utf-8")
    _git(repo, "add", "b.txt")
    _git(repo, "commit", "-m", "side")
    side_sha = _git(repo, "rev-parse", "HEAD")

    _git(repo, "checkout", "main")
    (repo / "c.txt").write_text("main\n", encoding="utf-8")
    _git(repo, "add", "c.txt")
    _git(repo, "commit", "-m", "main-advance")
    main_sha = _git(repo, "rev-parse", "HEAD")

    return repo, base_sha, side_sha


class PrePushGuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self._env_backup = {
            k: os.environ.get(k)
            for k in ("ALLOW_MAIN_PUSH", "ALLOW_FORCE_MAIN", "PRE_PUSH_GUARD_CONFIG", "PRE_PUSH_GUARD_REPO")
        }
        for k in self._env_backup:
            os.environ.pop(k, None)

    def tearDown(self) -> None:
        for k, v in self._env_backup.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_1_blocks_deleting_main_on_any_repo(self) -> None:
        code, msg = GUARD.evaluate_push(
            "origin",
            "https://github.com/anyone/sandbox-repo.git",
            [("(delete)", GUARD.ZERO_SHA, "refs/heads/main", "a" * 40)],
            protected_repos=set(),
        )
        self.assertEqual(code, 1)
        self.assertIn("deleting branch 'main'", msg)

    def test_2_blocks_force_push_to_main_globally(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, base_sha, side_sha = _make_diverged_repo(Path(tmp))
            main_sha = _git(repo, "rev-parse", "main")
            code, msg = GUARD.evaluate_push(
                "origin",
                "https://github.com/anyone/non-protected-repo.git",
                [("refs/heads/side", side_sha, "refs/heads/main", main_sha)],
                protected_repos=set(),
                repo_dir=str(repo),
            )
            self.assertEqual(code, 1)
            self.assertIn("non-fast-forward", msg)

            # Fast-forward from base_sha -> main_sha on unprotected repo passes
            code_ff, _ = GUARD.evaluate_push(
                "origin",
                "https://github.com/anyone/non-protected-repo.git",
                [("refs/heads/main", main_sha, "refs/heads/main", base_sha)],
                protected_repos=set(),
                repo_dir=str(repo),
            )
            self.assertEqual(code_ff, 0)

    def test_3_blocks_direct_push_to_main_on_protected_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, base_sha, _ = _make_diverged_repo(Path(tmp))
            main_sha = _git(repo, "rev-parse", "main")
            code, msg = GUARD.evaluate_push(
                "origin",
                "git@github.com:Acme/Web-Prod.git",
                [("refs/heads/main", main_sha, "refs/heads/main", base_sha)],
                protected_repos={"acme/web-prod"},
                repo_dir=str(repo),
            )
            self.assertEqual(code, 1)
            self.assertIn("direct push to 'main'", msg)

    def test_4_allows_feature_branch_push_on_protected_repo(self) -> None:
        code, msg = GUARD.evaluate_push(
            "origin",
            "https://github.com/acme/web-prod.git",
            [("refs/heads/feat/safe-change", "b" * 40, "refs/heads/feat/safe-change", GUARD.ZERO_SHA)],
            protected_repos={"acme/web-prod"},
        )
        self.assertEqual(code, 0)
        self.assertEqual(msg, "")

    def test_5_allows_emergency_override_and_cli_stdin_invocation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            repo, base_sha, _ = _make_diverged_repo(tmp_path)
            main_sha = _git(repo, "rev-parse", "main")
            cfg = tmp_path / "protected-repos.txt"
            cfg.write_text("# comment\nacme/web-prod\n", encoding="utf-8")

            env = dict(os.environ)
            env["PRE_PUSH_GUARD_CONFIG"] = str(cfg)
            stdin_line = f"refs/heads/main {main_sha} refs/heads/main {base_sha}\n"

            blocked = subprocess.run(
                [sys.executable, str(GUARD_PATH), "origin", "https://github.com/acme/web-prod.git"],
                cwd=str(repo),
                input=stdin_line,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
            )
            self.assertEqual(blocked.returncode, 1)
            self.assertIn("BLOCKED", blocked.stderr)

            env["ALLOW_MAIN_PUSH"] = "1"
            allowed = subprocess.run(
                [sys.executable, str(GUARD_PATH), "origin", "https://github.com/acme/web-prod.git"],
                cwd=str(repo),
                input=stdin_line,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
            )
            self.assertEqual(allowed.returncode, 0)


if __name__ == "__main__":
    unittest.main()
