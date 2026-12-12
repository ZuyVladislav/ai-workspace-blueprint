#!/usr/bin/env python3
"""Global Git pre-push guard for AI-assisted development.

Invariants:
1. Globally blocks deleting or force-pushing (non-fast-forward) main/master on ANY repo
   (unless ALLOW_FORCE_MAIN=1 is explicitly set).
2. Blocks direct pushes to main/master on repositories listed in protected-repos.txt
   (requiring feature/staging branches + Pull Requests, unless ALLOW_MAIN_PUSH=1 is set).
3. Always allows pushes to feature/fix/staging branches and tags.

Zero external dependencies (Python 3.10+ standard library).
"""
from __future__ import annotations

import os
import pathlib
import re
import subprocess
import sys

ZERO_SHA = "0" * 40
PROTECTED_BRANCHES = {"refs/heads/main", "refs/heads/master"}
HOOKS_DIR = pathlib.Path(__file__).resolve().parent


def resolve_config_file() -> pathlib.Path:
    override = os.environ.get("PRE_PUSH_GUARD_CONFIG", "").strip()
    if override:
        return pathlib.Path(override)
    return HOOKS_DIR / "protected-repos.txt"


def load_protected_repos(config_file: pathlib.Path | None = None) -> set[str]:
    target = config_file or resolve_config_file()
    repos: set[str] = set()
    if target.is_file():
        for raw in target.read_text(encoding="utf-8").splitlines():
            line = raw.split("#", 1)[0].strip().lower()
            if line:
                repos.add(line)
    return repos


def extract_repo_slug(remote_url: str) -> str:
    override = os.environ.get("PRE_PUSH_GUARD_REPO", "").strip().lower()
    if override:
        return override
    url = remote_url.strip()
    match = re.search(
        r"(?:github\.com|gitlab\.com|bitbucket\.org)[:/]([^/]+/[^/]+?)(?:\.git)?/?$",
        url,
        re.IGNORECASE,
    )
    if match:
        return match.group(1).lower()
    return url.lower()


def is_fast_forward(remote_sha: str, local_sha: str, repo_dir: str | None = None) -> bool:
    if remote_sha == ZERO_SHA or not remote_sha:
        return True
    result = subprocess.run(
        ["git", "merge-base", "--is-ancestor", remote_sha, local_sha],
        cwd=repo_dir,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return result.returncode == 0


def evaluate_push(
    remote_name: str,
    remote_url: str,
    updates: list[tuple[str, str, str, str]],
    *,
    protected_repos: set[str] | None = None,
    repo_dir: str | None = None,
) -> tuple[int, str]:
    repo_slug = extract_repo_slug(remote_url)
    protected = load_protected_repos() if protected_repos is None else protected_repos
    is_prod_repo = repo_slug in protected

    allow_main = os.environ.get("ALLOW_MAIN_PUSH") == "1"
    allow_force = os.environ.get("ALLOW_FORCE_MAIN") == "1"

    for _local_ref, local_sha, remote_ref, remote_sha in updates:
        if remote_ref not in PROTECTED_BRANCHES:
            continue

        branch_short = remote_ref.rsplit("/", 1)[-1]

        if local_sha == ZERO_SHA:
            if not allow_force:
                return (
                    1,
                    f"\n[PRE-PUSH GUARD] BLOCKED: deleting branch '{branch_short}' in '{repo_slug}' is forbidden.\n"
                    f"Override (only if strictly intended): ALLOW_FORCE_MAIN=1 git push ...\n",
                )
            continue

        if not is_fast_forward(remote_sha, local_sha, repo_dir=repo_dir):
            if not allow_force:
                return (
                    1,
                    f"\n[PRE-PUSH GUARD] BLOCKED: non-fast-forward (force-push) to '{branch_short}' in '{repo_slug}' is forbidden.\n"
                    f"Run git pull --rebase or open a Pull Request instead. Override: ALLOW_FORCE_MAIN=1 git push ...\n",
                )
            continue

        if is_prod_repo and not allow_main:
            return (
                1,
                f"\n[PRE-PUSH GUARD] BLOCKED: direct push to '{branch_short}' on protected repo '{repo_slug}' (remote '{remote_name}').\n"
                f"Expected workflow: push a feat/<slug> or staging branch and open a Pull Request to '{branch_short}'.\n"
                f"Emergency hotfix override: ALLOW_MAIN_PUSH=1 git push {remote_name} {branch_short}\n",
            )

    return 0, ""


def main() -> int:
    if len(sys.argv) < 3:
        return 0

    remote_name = sys.argv[1]
    remote_url = sys.argv[2]

    updates: list[tuple[str, str, str, str]] = []
    for raw in sys.stdin.read().splitlines():
        line = raw.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) >= 4:
            updates.append((parts[0], parts[1], parts[2], parts[3]))

    code, message = evaluate_push(remote_name, remote_url, updates)
    if message:
        print(message, file=sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
