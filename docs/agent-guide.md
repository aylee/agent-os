# Agent Guide

This is the detailed shared guide for agents operating the public Agent-OS
starter. AGENTS.md stays compact; this file explains how to navigate the
filesystem without flooding context or creating competing sources of truth.

## Purpose

Agent-OS is a portable, Markdown-first operating system for agent-assisted
knowledge work. A release copy must remain useful:

- without Git,
- without a database or daemon,
- without an online integration,
- in a local or synchronized folder,
- through Claude Code, Codex, or a generic file-capable agent.

The shipped workspace is fictional. Personalization changes user-owned
content; it does not turn private history into public examples.

## Orientation sequence

Read in this order:

1. AGENTS.md for invariants and safety.
2. agent-os.yaml for the instance and state boundary.
3. The smallest task-specific entry point.
4. Deeper references only when the entry point links them or the task requires
   them.

Do not read every binder, workstream, receipt, memory file, guide, and skill.
Progressive disclosure is a reliability mechanism, not just a context-saving
preference.

## Routing map

| Topic | Owner of record | Notes |
| --- | --- | --- |
| Project identity and durable context | desk/<project>/BINDER.md | Read before acting on a named project |
| Current project execution | Linked WORKSTREAM.md | Owns current truth and one next action |
| Domain responsibilities and priorities | areas/<area>/ | Durable cross-project context |
| Reusable references and templates | library/ | Load only relevant files |
| Durable decision rationale | memory/decisions/ | Point-in-time rationale, not live status |
| Corrections and periodic reviews | memory/corrections/ and memory/reviews/ | Curated learning loop |
| Lifecycle evidence | state/receipts/ | Immutable and best-effort |
| Boundary continuation | state/handoffs/ | Optional, revision-anchored |
| Machine-private runtime data | External local state | Never store inside the portable root |

## Folder model

### desk/

A project binder is a directory with BINDER.md plus its briefs, specs,
research, and other durable artifacts.

Rules:

- Keep project-specific artifacts inside their binder.
- BINDER.md describes the project, important links, and durable context.
- Link to the active workstream instead of copying its status or next action.
- Read the binder before inventing context about a named project.
- Ask before creating a durable binder for a one-off request.
- desk/z_archive/ may retain completed fictional projects; it is a binder
  lifecycle convention, not operating-state storage.

Create binders from `library/templates/binder.md`. Binder v1 frontmatter has
exactly these required fields:

~~~yaml
---
schema_version: 1
id: "binder-project-slug"
status: active
started_at: "2026-04-06"
workstream: "state/workstreams/project-slug/WORKSTREAM.md"
---
~~~

`id` is `binder-<directory-slug>`. `status` is `active`, `parked`, or
`closed`. Active and parked binders point to an existing workspace-relative
workstream; a closed binder may use `workstream: null`. The body keeps the
exact sections `Project`, `Purpose`, `Durable Context`, `Artifacts`, and
`Active State`, in that order. Active State is a pointer, never a copy of
current truth or a next action. Artifact entries use paths relative to the
binder; frontmatter workstream paths remain relative to the workspace root.

### areas/

Areas hold durable responsibilities and cross-project context. The starter's
work area anchors weekly plans, commitments, and backburner items. Those files
can remain useful without any external project-management system.

### library/

library/ contains:

- reference/ for durable preferences, conventions, and frameworks,
- templates/ for reusable document and state shells,
- guides/ for progressive-disclosure documentation,
- scripts/ for safe repo-local utilities,
- dotfiles/ for optional runtime configuration examples.

Dotfiles are not the canonical home of skills. Canonical project skill sources
live under .agents/skills/; runtime-specific copies are generated adapters.

### state/

state/ is portable operating state:

- workstreams/ contains bounded canonical snapshots,
- receipts/ contains immutable transition evidence,
- handoffs/ contains optional boundary packets.

Read docs/state-protocol.md before writing here. Portable state is
intentionally part of the instance. It may be tracked by Git, but does not
depend on Git.

### memory/

memory/ is curated and durable:

- decisions/ for rationale that should outlive current work,
- corrections/ for reusable learnings and misfires,
- reviews/ for periodic reflection.

Portable session export is outside the v1 contract, including automatic
"sanitized" summaries. Raw and generated session material stays in external
local state. A person or agent may deliberately promote a reviewed decision,
correction, review, or reusable lesson. Current execution state belongs in a
workstream, not memory.

## Workstream lifecycle

Create a workstream when work must resume across sessions or agents. Do not
create one for every short conversation.

1. Use library/templates/workstream.md.
2. Give it a stable ID and relative binder link when applicable.
3. Keep only objective, current truth, open decisions, artifact index,
   verification, and one next action.
4. Increase revision after each successful update.
5. Create a receipt for each successful workstream revision transition, not
   for ordinary document edits.
6. Set status to parked when resumable but not current, blocked only for a
   named external condition, and closed when deliberately complete.

Do not create a state archive tree or append a session diary. Close or distill
instead.

## Handoff policy

Ordinary closeout updates the canonical workstream and creates a receipt. It
does not require a separate continuation brief.

Create a handoff only for a real boundary:

- another runtime or agent will continue,
- work moves to another machine,
- the context window is ending before continuation,
- or parallel workers need an explicit scoped transfer.

The handoff points to artifacts and the exact base revision. It never replaces
the workstream, and it is never edited when consumed.

## Cloud synchronization

Dropbox, Google Drive, iCloud, and similar providers synchronize files; they
do not provide transactional state coordination.

Agent-OS v1 therefore permits one active writer:

1. Wait for sync before editing.
2. Re-check the workstream revision.
3. Write and verify the snapshot.
4. Create a uniquely named receipt.
5. Wait for sync before switching devices or runtimes.

If a conflicting copy appears, preserve every version and follow
library/guides/cloud-sync.md. Never auto-merge current state.

## Local state and privacy

agent-os.yaml contains a local-state key, not a secret. The runtime uses it to
resolve an external directory for credentials, raw transcripts, indexes,
caches, locks, integration settings, and logs.

Portable files must:

- use workspace-relative links,
- remain understandable when local state is unavailable,
- exclude secrets and private integration tokens,
- exclude raw prompts, hidden reasoning, and verbose tool output,
- avoid symlink dependencies on machine-local paths.

See docs/state-protocol.md and library/guides/backup-and-restore.md.

## Runtime neutrality

AGENTS.md and neutral docs own policy. Skills encode procedures:

- .agents/skills/ is the canonical project skill source,
- .claude/skills/ is a generated Claude Code projection,
- user-global skill collections are optional and outside this instance.

Claude and Codex should expose equivalent outcomes, even when invocation
syntax or metadata differs. A generic agent follows
docs/generic-agent-guide.md directly.

Do not claim full parity for an untested runtime. Claim protocol compatibility
when it can read the contract and safely follow the state rules.

## Gitless behavior

When Git is unavailable:

- use file modification time only to suggest recent candidates,
- inspect files directly rather than relying on diffs,
- write durable state and review artifacts normally,
- skip commit and PR steps without treating closeout as failed,
- use the documented backup mechanism for recovery.

When Git is present, it remains optional history and contribution tooling.
Never infer permission to commit, push, or publish from a state update.

## Demo content and setup

Shipped files under areas/, desk/, state/, and parts of memory/ form a static
fictional snapshot dated 2026-04-06. It is an explorable example, not a claim
about the current date. Keep the story coherent and clearly non-personal.

Setup may personalize:

- agent-os.yaml,
- library/reference/me.md,
- area context and planning files,
- demo binders and workstreams,
- optional local integration configuration.

Before replacing examples, show the affected paths and obtain confirmation.
Do not rewrite AGENTS.md or canonical protocol docs with personal preferences.

## Working and writing style

For a document task:

1. Shape the request and done state.
2. Load the owning binder and only relevant references.
3. Draft from a template when one fits.
4. Iterate on substance.
5. Edit for clarity and voice.
6. Update current state only if the work is multi-session.

For repo maintenance:

1. Read library/guides/maintainer-workflow.md.
2. Keep public changes understandable without private source-workspace context.
3. Update canonical docs before runtime-specific adapters.
4. Run the public-hygiene audit and relevant state/link checks.

## Safety

- Ask before destructive deletion, external publication, whole-binder moves,
  history rewriting, or replacing divergent state.
- Preserve unrelated user changes in a dirty workspace.
- Prefer reversible, scoped changes.
- Do not invent credentials, integration results, verification, or history.
- State what was verified and what remains uncertain.
