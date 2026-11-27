# Architecture & Governance Invariants

When one developer or a small studio runs AI coding agents (Codex, Claude Code, Antigravity) across **5–10 unrelated workstreams** — product code, servers, client consulting, research, and operations — a single flat folder breaks down quickly: agents overwrite sibling files, reload megabytes of stale transcripts, trigger wake loops, or replay external clicks after a disconnect.

`ai-workspace-blueprint` organizes heterogeneous work around five concrete invariants.

## 1. Department → Center + Sections + Shared

```text
workspace-root/
├── workspace-org.json          # Single source of truth (validated against JSON Schema)
├── Archive/                    # Copy-only 365-day retention area (automaticDeletion=false)
└── <Department>/
    ├── DEPARTMENT.md           # Mandate, write-scope rules, default context policy
    ├── AGENTS.md               # Runtime anti-loop, hop-limit, and safety rules
    ├── Shared/
    │   └── CONTEXT.md          # Active goals, decisions, blockers (strictly <= 12 KB)
    ├── Center/                 # Department dispatcher & cross-section coordinator
    └── <Section>/              # Execution scope (primary write boundary for section chat)
```

- **Read-wide:** any section chat may read its `DEPARTMENT.md` and `Shared/CONTEXT.md`.
- **Write-scoped:** a section chat writes only to its own folder. Cross-section modifications require coordination via `Center`.

## 2. Strict Context Budget (`<= 12 KB`)

Each department maintains one compact `Shared/CONTEXT.md` capped at `12 288` bytes (enforced by `awb validate`).
- Store only active goals, stable decisions, open blockers, and file pointers to evidence.
- Never paste raw chat transcripts, full tool outputs, `.sqlite`, `.jsonl`, or secrets into `Shared/`.

## 3. Anti-Loop Wake Protocol (`pull-final`, `max_hops: 1`)

Multi-chat agent systems easily burn token budgets in polite ping-pong loops (`ACK -> status? -> working -> ACK`).
- **Pull-final:** coordinators pull results at real checkpoints instead of exchanging ACK traffic or polling in loops.
- **Hop cap:** `max_hops: 1` — a woken department may finish locally, never chain-wake another department chat.
- **Deduplication:** every wake carries a `command_id`; duplicates are rejected without re-running.
- **Compact wakes:** wake payloads stay under `2 500` characters and pass evidence file paths instead of raw logs.

## 4. Fail-Closed Idempotent `ActionLedger`

Before any side-effecting external action (UI button click that spends credits, sending an external message, triggering a publish/deploy), the agent claims a stable semantic intent key via `O_CREAT | O_EXCL` + `fsync`:
- First attempt creates an immutable `<sha256>.json` claim file.
- Second attempt (after disconnect, retry, or restart) hits `EEXIST` and fails closed with `action_already_claimed_no_retry` (or `action_outcome_uncertain_no_retry`), forcing the agent to **inspect real state** instead of replaying the action.

## 5. Resource-Safe Bounded Validation

`awb validate` streams entries with `os.scandir`, never follows symlinks/junctions, and enforces both `--max-items` and `--timeout`. If either cap is reached, validation fails closed instead of exhausting RAM on giant trees.
