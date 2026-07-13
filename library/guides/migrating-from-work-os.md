# Migrating from Work-OS

Agent-OS is the successor to the earlier Work-OS starter. The migration is a
manual, inspectable conversion rather than an in-place updater. Preserve the
old workspace until the new copy passes restore and generic-agent checks.

## What stays familiar

These durable surfaces keep their roles:

- desk/ for project binders and project artifacts,
- areas/ for durable responsibilities and planning,
- library/ for references, templates, guides, and utilities,
- memory/ for curated decisions, corrections, and reviews,
- AGENTS.md as the neutral agent contract,
- CLAUDE.md as a thin runtime shim.

## What changes

| Work-OS | Agent-OS |
| --- | --- |
| Work-OS or work-os identity | Agent-OS or agent-os |
| cc_state/ with mixed tracked/untracked guidance | Tracked portable state/ with explicit schemas |
| Ad hoc plan, trace, note, and spike files | One bounded WORKSTREAM.md snapshot per resumable workstream |
| Session or next-agent briefs at every closeout | Boundary-only state/handoffs/ |
| Git history as an assumed recovery path | Git optional; independent backup/restore required |
| Runtime-specific skill source | Canonical .agents/skills/ plus generated runtime adapters |
| Private runtime data inside or beside repo files | External local-state path keyed by agent-os.yaml |
| review workflow name | weekly-review, to distinguish reflection from artifact/code review |

## Migration procedure

### 1. Freeze and back up

Stop agents and sync clients from writing, let current synchronization finish,
and create an out-of-band backup following backup-and-restore.md. Do not
delete or rename the original yet.

### 2. Establish the instance

Start from a fresh Agent-OS release copy. Copy user-owned areas, binders,
library references, and curated memory into their corresponding locations.

Replace the fictional values in agent-os.yaml:

- generate a new UUID for instance.id,
- choose a display name and profile,
- choose a unique, non-secret local_state_key,
- keep writer_mode as single-active-writer for v1.

Do not reuse the key of another live copy.

### 3. Convert cc_state

Inventory every old cc_state file and classify it:

- still-resumable execution state,
- durable accepted artifact or decision,
- historical evidence,
- throwaway scratch.

For each resumable unit:

1. Create state/workstreams/<slug>/WORKSTREAM.md from
   library/templates/workstream.md.
2. Assign a stable workstream ID.
3. Distill the old material into the six canonical sections. Do not copy a
   session diary wholesale.
4. Link any owning binder and accepted plan using workspace-relative paths.
5. Set status honestly and provide exactly one next action, or the exact
   `None — closed.` sentinel for a closed workstream.
6. Create the workstream's `create` receipt with `parent_revision: 0` and
   `result_revision: 1`.

Promote accepted artifacts to the owning binder, library, or memory location.
Retain historical material only when it has real evidentiary value. Delete
scratch only after the owner approves. Do not recreate cc_state as an archive.

### 4. Separate private local state

Move credentials, raw transcripts, search indexes, caches, locks, integration
settings, and verbose logs out of the portable tree. Resolve the external path
from agent-os.yaml as described in docs/state-protocol.md.

Portable session export is outside the Agent-OS v1 contract. Move any old
`memory/sessions/` exports to external local state. Promote only a manually
reviewed decision, correction, review, or reusable lesson into the matching
portable memory directory; do not move generated session summaries wholesale.

### 5. Rebuild adapters

Treat .agents/skills/ as canonical. Regenerate supported runtime adapters
rather than copying drifted runtime-specific folders. Runtime setup must not
overwrite user-global settings or delete skills it does not own.

Rename explicit invocations of the old weekly review workflow to
weekly-review. Do not create an alias solely for backward compatibility if it
would consume model discovery context or collide with artifact review.

### 6. Update links and identity

Replace live references to Work-OS and cc_state in user-authored docs. Keep
the old terms only in this migration guide, historical decision records, or
clearly named compatibility fixtures.

If using Git and the hosted repository has been renamed, update the remote
after the rename succeeds. Repository rename is not required for a local
filesystem migration.

### 7. Validate before cutover

In the new copy:

- read every active workstream and resolve its relative links,
- verify one current owner for status and next action,
- confirm state has no secrets, raw transcripts, absolute paths, or hostnames,
- run the public-hygiene and runtime-adapter checks,
- perform a Gitless generic-agent orientation and state update,
- restore the backup into a separate path containing spaces,
- test cloud synchronization sequentially if it will be used.

Only then make the new Agent-OS directory the live workspace. Keep the old
backup for the chosen retention period.

## Rollback

If validation fails, stop writing to the new instance and return to the frozen
Work-OS copy. Preserve both trees. Fix the migration procedure or data
classification before trying again; do not merge partially migrated current
state back into the old workspace automatically.
