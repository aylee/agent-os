# Conventions

Portable naming, metadata, and lifecycle rules for Agent-OS artifacts.

## Paths and names

- Use kebab-case for directories and Markdown filenames.
- Put project artifacts inside their owner binder: `desk/<project>/`.
- Use workspace-relative links. Never persist home-directory or machine-specific paths.
- Give binders, workstreams, receipts, and handoffs stable unique IDs.

## Artifact metadata

Use YAML frontmatter when an artifact has lifecycle state:

```yaml
---
status: draft
type: spec
created_at: "2026-07-13T00:00:00Z"
updated_at: "2026-07-13T00:00:00Z"
---
```

Use UTC RFC 3339 timestamps. Do not copy the current project status into every artifact; the linked workstream owns resumable execution state.

## Ownership

- `BINDER.md` owns project identity, durable context, and stable artifact links.
- `state/workstreams/` owns current truth, verification, open decisions, and one next action.
- `memory/` owns curated decisions, corrections, reviews, and reusable lessons.
- Receipts are workstream-transition evidence. Handoffs are boundary packets. Neither is current state.

## Lifecycle

Prefer explicit status changes over deletion. Active workstreams become `parked`, `blocked`, or `closed` at the same stable path. A binder may move to `desk/z_archive/` when the whole project is no longer active, but its workstream remains at its stable state path while referenced.

Never assume version history or synchronization preserves a deleted fact. Ask before deleting, archiving, publishing, or moving artifacts across repositories.
