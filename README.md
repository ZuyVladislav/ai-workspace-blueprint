# AI Workspace Blueprint

[![CI](https://github.com/ZuyVladislav/ai-workspace-blueprint/actions/workflows/ci.yml/badge.svg)](https://github.com/ZuyVladislav/ai-workspace-blueprint/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](pyproject.toml)

[Русская версия](README.ru.md)

**Centralized organization, context budgets, and fail-closed agent governance for heterogeneous multi-domain AI workflows** (Codex, Claude Code, Antigravity, Cursor).

When one developer or a small studio uses AI coding agents across 5–10 unrelated tracks (product code, servers, client projects, research, operations), flat folders fail fast: agents overwrite sibling files, reload megabytes of stale logs, wake each other in loops, or replay side-effecting clicks after a transport drop.

This repository packages a **declarative JSON Schema**, a **zero-dependency Python CLI (`awb`)**, a **filesystem-atomic `ActionLedger`** (Python + Node.js), and an **honest engineering postmortem** of what works in production and what becomes unnecessary bureaucracy.

---

## Core Architecture

```text
workspace-root/
├── workspace-org.json        # Declarative org schema (single source of truth)
├── Archive/                  # Copy-only 365-day archive (automaticDeletion: false)
└── <Department>/
    ├── DEPARTMENT.md         # Domain mandate + write-scope rules
    ├── AGENTS.md             # Runtime policy: pull-final, max_hops=1, wake caps
    ├── Shared/
    │   └── CONTEXT.md        # Compact active context (strictly <= 12 KB)
    ├── Center/               # Coordinator & cross-section handoffs
    └── <Section>/            # Primary write scope for each execution chat
```

### Five Enforced Invariants

1. **Read-wide / Write-scoped isolation:** a section agent reads `DEPARTMENT.md` and `Shared/CONTEXT.md`, but writes only inside its own section folder. Cross-section changes go through `Center`.
2. **12 KB context budget (`CONTEXT.md <= 12288` bytes):** `awb validate` fails if `CONTEXT.md` grows past its budget or if secrets / raw `.sqlite` / `.jsonl` transcripts leak into `Shared/`.
3. **Anti-loop wake protocol (`pull-final`, `max_hops: 1`):** rejects duplicate `command_id`, forbids ACK ping-pong and chain-waking other departments, and caps wake payloads at `< 2500` chars.
4. **Fail-closed idempotent `ActionLedger` (`O_CREAT | O_EXCL` + `fsync`):** one immutable `<sha256>.json` claim per `(session, target, intent)`. After a disconnect or restart, replay fails closed with `action_already_claimed_no_retry` or `action_outcome_uncertain_no_retry` — forcing state verification instead of double-clicking or double-spending.
5. **Non-destructive lifecycle & bounded scans:** `copy-only-no-purge` backups (no `/MIR` or `--delete`), 365-day archival receipts with `automaticDeletion: false`, and streaming directory checks with hard item/timeout caps to prevent OOM freezes.

---

## Quick Start

Zero external runtime dependencies (Python 3.10+ standard library):

```bash
git clone https://github.com/ZuyVladislav/ai-workspace-blueprint.git
cd ai-workspace-blueprint
python -m pip install --no-build-isolation --no-deps -e .
```

### 1. Scaffold a multi-domain workspace

```bash
awb init --config examples/solo-studio/workspace-org.json --root ./my-workspace
```

### 2. Validate structure, 12 KB context budgets, and hygiene (bounded scan)

```bash
awb validate --root ./my-workspace --max-items 5000 --timeout 10
```

### 3. Archive a completed section (copy-only + 365-day receipt)

```bash
awb archive --root ./my-workspace --dept Product --section QA --reason "v1_shipped"
```

### 4. Guard a side-effecting action with `ActionLedger`

```bash
# First attempt succeeds atomically (O_CREAT | O_EXCL + fsync)
awb ledger claim --dir ./claims --session sess-1 --target tab-7 --intent publish_release_v1

# Any replay fails closed (exit code 2: action_already_claimed_no_retry)
awb ledger claim --dir ./claims --session sess-1 --target tab-7 --intent publish_release_v1
```

A standalone Node.js implementation is also provided in [`patterns/action-ledger.mjs`](patterns/action-ledger.mjs).

### 5. Enforce Fail-Closed `pre-push` Guard for AI Agents

A zero-dependency global Git hook in [`patterns/git-hooks/`](patterns/git-hooks/) prevents autonomous coding agents from deleting or force-pushing `main`/`master` anywhere, and blocks direct pushes to `main`/`master` on production repositories (enforcing feature branches + Pull Requests):

```bash
mkdir -p ~/.git-hooks
cp patterns/git-hooks/pre-push patterns/git-hooks/pre_push_guard.py ~/.git-hooks/
cp patterns/git-hooks/protected-repos.example.txt ~/.git-hooks/protected-repos.txt
chmod +x ~/.git-hooks/pre-push ~/.git-hooks/pre_push_guard.py
git config --global core.hooksPath ~/.git-hooks
```

Edit `~/.git-hooks/protected-repos.txt` with `owner/repo` slugs requiring Pull Requests. For intentional emergency hotfixes, pass `ALLOW_MAIN_PUSH=1 git push origin main`.

---

## Honest Lessons Learned (When to Use — and When Not To)

This blueprint originated from a real 10-department AI workspace setup that was later **simplified for solo daily work**. Full details are in [`docs/lessons-learned.md`](docs/lessons-learned.md):

- **Where the full department hierarchy shines:** small studios, agencies, or multi-track consultancies juggling 5+ unrelated domains with strict separation between clients, infrastructure, and sensitive research.
- **Where it becomes excess bureaucracy:** a solo developer working mainly inside 1–3 code repositories. Without automated ticket queues, a single person becomes the manual dispatcher between too many folders.
- **What proved indispensable everywhere:** even if you skip the department tree, take the four primitives — **12 KB `CONTEXT.md`**, **`ActionLedger`**, **`copy-only-no-purge` retention**, and **bounded streaming validation**.

---

## Testing

```bash
python -m unittest discover -s tests -v
node --test tests/test_action_ledger.mjs
```

## Documentation

- [`docs/architecture.md`](docs/architecture.md) — governance model and invariants
- [`docs/lessons-learned.md`](docs/lessons-learned.md) — trade-offs and solo-vs-studio guidance
- [`patterns/copy-only-backup.md`](patterns/copy-only-backup.md) — non-destructive backup rules
- [`schemas/workspace-org.schema.json`](schemas/workspace-org.schema.json) — JSON Schema (Draft 2020-12)

## License

Licensed under the [Apache License 2.0](LICENSE).
