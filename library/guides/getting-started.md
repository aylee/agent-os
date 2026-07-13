# Getting Started

Agent-OS is usable before setup. First explore the fictional knowledge-work
profile, then replace it deliberately with your own context.

The fictional profile is a static snapshot dated April 6, 2026. Treat its
dates as coherent sample data rather than current commitments.

## Start with the demo

The starter includes:

- weekly focus in areas/work/plans.md,
- commitments and backburner items,
- two active project binders under desk/,
- durable writing references and templates,
- a decision example in memory/,
- two resumable project workstreams under state/workstreams/.

Open the Agent-OS root in your preferred agent and ask:

> Read AGENTS.md and agent-os.yaml. Summarize the current demo desk, then open
> the active mobile-app-redesign workstream and report its objective, current truth,
> verification, and one next action.

This works through a native Claude or Codex adapter or through any agent that
can follow docs/generic-agent-guide.md.

## Personalize safely

Ask the agent to run the setup workflow. Before it writes, it should preview
the files it will replace and ask for confirmation.

For identical behavior across runtimes, use the answers schema and
preview/apply transaction in `docs/setup-contract.md`.

Setup-owned surfaces include:

- agent-os.yaml for the instance UUID, display name, profile, and unique local
  state key,
- library/reference/me.md for identity and writing voice,
- areas/work/ for durable context, priorities, and commitments,
- desk/ for real projects and artifacts,
- fictional workstreams that no longer belong after personalization,
- optional machine-local integration settings.

Setup must not rewrite AGENTS.md, CLAUDE.md, canonical protocol docs, global
runtime settings, or unowned global skills. Private credentials and raw
transcripts belong in external local state, not in the Agent-OS root.

If setup is unavailable, edit the same files directly. Keep a backup until
the personalized copy passes the orientation and restore checks.

## Your first day

### See the desk

Ask for a desk summary. The agent should read the current area plan, active
binders, commitments, and backburner without recursively loading every
artifact.

### Open a project

Name a project and ask the agent to open it. It should:

1. read desk/<project>/BINDER.md,
2. follow the linked active workstream when present,
3. distinguish durable project context from current execution state,
4. report the one next action.

### Draft an artifact

Ask for a brief, spec, RFC, research note, or decision. The agent should keep
the draft in the owning binder and load only the relevant references and
template.

### Resume current work

Ask the agent to open a workstream. It should read the complete snapshot,
verify artifact links, and follow docs/state-protocol.md for any update.

## Your first week

### Calibrate writing voice

Add a few representative examples to the writing reference surfaces. Prefer
examples you own and may safely store in this workspace. Do not copy private
team documents into a synchronized personal instance without permission.

### Use shape and grill deliberately

Use shaping when the task needs a clear problem, owner, done state, and
constraints. Say "grill me" when you want one decision-bearing question at a
time before work begins. Grilling should not mutate files until you ask for a
synthesis or action.

### Run weekly review

Weekly review compares plans, project state, commitments, corrections, and
recent file activity. It must work without Git; modification times are a
fallback signal rather than truth.

### Create state only when work must resume

Short tasks can finish in conversation. For multi-session or multi-agent
work, create a bounded workstream from library/templates/workstream.md.

## How the system compounds

The loop is:

~~~text
Work -> Update current state -> Distill durable learning -> Apply
~~~

- state/workstreams/ says what is true now and what happens next.
- state/receipts/ records workstream-transition evidence.
- state/handoffs/ accelerates a real continuation boundary.
- memory/ preserves curated rationale and reusable lessons.

Do not turn memory into automatic transcript storage or workstreams into
session diaries.

## No Git

Git is optional. In an ordinary folder you can still:

- open and resume projects,
- draft and edit artifacts,
- update workstreams and create receipts,
- use modification times to suggest recently changed files,
- run weekly review and closeout,
- back up and restore the complete workspace.

If you add Git later, initialize it only after reviewing which local files
should remain private.

## Synchronized folders

Dropbox, Google Drive, iCloud Drive, and similar services are supported with
one active writer at a time. Wait for sync before switching devices or
runtimes, and never auto-merge a conflicted WORKSTREAM.md.

Read library/guides/cloud-sync.md before relying on a synchronized folder.

## Backup

Create an out-of-band, versioned snapshot before personalization and
periodically thereafter. Sync is not backup. Test restoration into an empty
path without .git.

Read library/guides/backup-and-restore.md.
