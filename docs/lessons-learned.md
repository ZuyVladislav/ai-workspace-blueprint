# Lessons Learned: Where Departments Help — and Where They Don't

This blueprint comes from running a real multi-department AI workspace across 10+ concurrent domains (software engineering, infrastructure, client work, research, and personal automation).

We eventually **retired the full 10-department hierarchy for solo day-to-day work** — and keeping that postmortem honest is the most useful part of this repository.

## Why the Full Hierarchy Was Too Heavy for One Person

1. **Governance friction beats speed on small tasks.** When you are a solo engineer fixing a quick bug, deciding which department and section owns the change and routing it through a `Center` chat adds ceremony without adding value.
2. **A human still ends up as the glue.** Unless every cross-section handoff is driven by automated queues/scripts (like a dedicated ticket-to-PR pipeline), the solo operator becomes the manual dispatcher between department chats.
3. **Directory hierarchies age faster than live projects.** Projects merge, pivot, or end; maintaining a rigid corporate org chart for one person creates maintenance overhead.

## What Survived and Proved Genuinely Valuable

Even after dropping the full 10-department org chart in favor of focused project repos and specialized MCP tools, **four primitives from this blueprint stayed in daily production**:

| Primitive | Why it survived |
|---|---|
| **`CONTEXT.md <= 12 KB` budget** | Stops context rot cold. Forces crisp decisions and pointers instead of dumping logs into prompts. |
| **Fail-closed `ActionLedger` (`O_CREAT\|O_EXCL`)** | Eliminated duplicate side-effecting UI/API calls across reconnects and retries (zero double-spends). |
| **`copy-only-no-purge` + 365d retention** | Saved real work more than once when refactoring workspaces; zero accidental mirror-deletes. |
| **Bounded streaming diagnostics** | Prevented Windows/PowerShell OOM freezes when checking large backup or artifact trees. |

## When to Use the Full Blueprint vs. Just the Primitives

- **Use the full department blueprint** if you run a **small studio, agency, or multi-track solo consultancy** juggling 5+ unrelated domains with strict separation between client work, infrastructure, and sensitive research.
- **Pick only the primitives (`ActionLedger`, 12 KB `CONTEXT.md`, `copy-only-no-purge`, `awb validate`)** if you work primarily inside 1–3 active software repositories.
