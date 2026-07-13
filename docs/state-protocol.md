# State Protocol

This document is the canonical contract for portable Agent-OS operating
state. It defines what an agent may resume, what counts as evidence, and how
multiple runtimes avoid silently overwriting one another.

## Design goals

- A person can inspect and repair all portable state with a text editor.
- Claude Code, Codex, and any file-capable agent resume from the same files.
- The protocol works in an ordinary folder, including Dropbox or Google
  Drive, without requiring Git.
- Current state has one owner. History and handoffs cannot become competing
  status documents.
- Private machine state is physically outside the portable workspace.

## Source-of-truth map

| Surface | Sole responsibility |
| --- | --- |
| desk/*/BINDER.md | Project identity, durable context, and stable artifact links |
| areas/ | Durable responsibilities, priorities, and commitments |
| state/workstreams/ | Canonical resumable execution state and one next action |
| state/receipts/ | Best-effort lifecycle evidence |
| state/handoffs/ | Optional transfer packets for real context boundaries |
| memory/ | Curated decisions, corrections, reviews, and reusable lessons |
| External local state | Credentials, raw transcripts, indexes, caches, locks, and logs |

A binder may point to a workstream, but it must not copy the workstream's
current status or next action. A receipt records that an operation happened;
it is not a backup and must never be used as current state.

## Workstream snapshots

Each workstream lives at:

~~~text
state/workstreams/<slug>/WORKSTREAM.md
~~~

The file is the complete resumable snapshot. It has exactly these required
frontmatter fields:

~~~yaml
---
id: "ws-example"
status: active
revision: 1
created_at: "2026-07-13T00:00:00Z"
updated_at: "2026-07-13T00:00:00Z"
binder: "desk/example/BINDER.md"
plan: null
---
~~~

Rules:

- id is stable and unique inside the instance. It is not derived from the
  current folder name and must not change if a workstream folder is renamed.
- status is one of active, parked, blocked, or closed.
- revision is an integer and increases by one after each successful update.
- created_at and updated_at use UTC RFC 3339 timestamps.
- binder and plan are workspace-relative paths or null.
- Paths are relative to the Agent-OS root. Never record an absolute path.

The body has exactly these sections:

1. Objective
2. Current Truth
3. Open Decisions
4. Artifact Index
5. Verification
6. One Next Action

Use `None.` when a non-terminal section has no entries. Keep the snapshot
concise enough to resume directly: aim for 400–800 words and treat 1,200 words
as the maximum. Move durable detail to a linked artifact instead of expanding
the snapshot. Do not add a session log. Receipts hold transition evidence;
memory holds lessons.

`One Next Action` contains exactly one concrete action while status is
`active`, `parked`, or `blocked`. A closed workstream has no next action and
must use the exact terminal sentinel:

~~~text
None — closed.
~~~

The reusable shell is library/templates/workstream.md.

## Updating a snapshot

Agent-OS v1 uses a sequential, single-active-writer model:

1. Read the complete snapshot and remember its revision.
2. Confirm the containing folder has finished syncing.
3. Immediately before writing, read the revision again.
4. If it changed, stop. Do not overwrite or auto-merge.
5. Update only the six canonical sections, increment revision by one, and set
   updated_at to the current UTC time.
6. When the runtime supports it, write a temporary file in the same directory
   and atomically rename it over WORKSTREAM.md.
7. Re-read the result and confirm its required fields and next-action rule.
8. Create a new immutable receipt for the workstream transition. Receipt
   failure does not roll back a valid snapshot; report it as missing evidence.
9. Wait for sync completion before another device or runtime writes.

If a cloud provider creates a conflicted copy, preserve every copy exactly as
found and follow library/guides/cloud-sync.md. Never pick a winner based only
on modification time.

## Receipts

Receipts are immutable files at:

~~~text
state/receipts/YYYY/MM/<YYYYMMDDTHHMMSSZ>-<event-id>.md
~~~

Required metadata:

~~~yaml
---
schema_version: 1
event_id: "evt-unique-id"
artifact_id: "ws-example"
artifact_path: "state/workstreams/example/WORKSTREAM.md"
operation: update
parent_revision: 1
result_revision: 2
occurred_at: "2026-07-13T00:00:00Z"
runtime: "generic"
device_id: "device-pseudonym"
outcome: succeeded
---
~~~

Receipts cover portable operating-state transitions only, including the
transition of a handoff from available to consumed. Do not create one for
drafting or editing an ordinary brief, spec, RFC, decision, review, plan, or
binder. If that work also changes a workstream, the receipt records the
workstream revision transition rather than the document edit.

`operation` is one of `create`, `update`, `park`, `block`, `close`, `reopen`,
`consume-handoff`, or `reconcile-conflict`. A `create` receipt uses
`parent_revision: 0` and `result_revision: 1` when it succeeds. A failed
create records `0` to `0`; a partial create records `0` to either `0` or `1`.
Other successful workstream
transitions advance exactly one revision. For `reconcile-conflict`,
`parent_revision` records the highest preserved conflicting revision and the
result advances it by one. `consume-handoff`
is the sole successful event that uses equal parent and result revisions: it
does not mutate the canonical workstream. `outcome` is `succeeded`, `failed`,
or `partial`. Agent-OS v1 receipts always identify a revisioned workstream;
hash-based document receipts are not part of this schema.

A `consume-handoff` receipt has exactly two additional required fields so the
evidence cannot ambiguously refer to “the latest” handoff:

~~~yaml
handoff_id: "handoff-<uuid>"
handoff_path: "state/handoffs/ws-example/<YYYYMMDDTHHMMSSZ>-handoff-<uuid>.md"
~~~

The path, handoff frontmatter, and receipt must all name the same handoff and
stable workstream ID. Other receipt operations must not include these fields.
All state timestamps use exact UTC second precision (`YYYY-MM-DDTHH:MM:SSZ`);
fractional seconds and offsets are not part of the v1 portable schema.

Receipt filenames and event IDs must be unique; use a UUID or comparable
random identifier. Never append to a shared receipt file. Receipt contents
may summarize the transition and verification, but must not include prompts,
document bodies, tool arguments, hostnames, credentials, private URLs, or
absolute paths.

The optional helper creates a collision-safe receipt, persists a pseudonymous
device ID in external local state, and refuses non-portable artifact paths:

~~~bash
python3 library/scripts/agent_os_state.py receipt --artifact-id ws-example --path state/workstreams/example/WORKSTREAM.md --operation update --parent-revision 1 --result-revision 2 --runtime generic --outcome succeeded
~~~

The reusable shell is library/templates/receipt.md.

## Boundary handoffs

Create a handoff only when work is actually crossing a runtime, agent,
machine, context-window, or parallel-worker boundary. Ordinary session
closeout does not require one.

Handoffs live at:

~~~text
state/handoffs/<workstream-id>/<YYYYMMDDTHHMMSSZ>-<handoff-id>.md
~~~

A handoff names its workstream and base revision and records only the delta
introduced by the transfer boundary. It points to existing artifacts instead
of copying current truth, open decisions, verification, or the workstream's
next action. It must not contain raw transcript text or secrets.

The body has exactly these sections:

1. Boundary
2. Base Snapshot
3. Boundary Delta
4. Artifact References
5. Risks and Approvals
6. Suggested Skills
7. Receiver First Action

`Receiver First Action` is the first orientation or safety check for the
receiver, normally to read the named workstream and verify that its base
revision is still current. It is not a second copy of `One Next Action`.

Handoffs are immutable. Do not mark one consumed by editing it. Consumption
creates a receipt, and any handoff whose base revision is older than the
current workstream is historical context rather than current truth.

The reusable shell is library/templates/handoff.md.

## Closing and retention

- active means currently being worked.
- parked means resumable but not currently active.
- blocked means a named external condition prevents meaningful progress.
- closed means the objective is complete or deliberately ended; its
  `One Next Action` section contains `None — closed.`.

A closed workstream stays at its stable path while it remains useful. Do not
create z_archive or another competing state tree. Distill durable rationale
into memory or project docs; delete only with explicit owner approval.

Receipts are lightweight evidence and may use a documented retention policy.
Handoffs may be removed after their referenced workstream has advanced and
the owner confirms they have no historical value.

## Local state boundary

agent-os.yaml provides state.local_state_key. Runtime-local state resolves to:

- $XDG_STATE_HOME/agent-os/<local_state_key>/ when XDG_STATE_HOME is set
- ~/.local/state/agent-os/<local_state_key>/ on macOS or Linux otherwise
- %LOCALAPPDATA%\\Agent-OS\\<local_state_key>\\ on Windows

The external location may contain credentials, raw transcripts, indexes,
caches, locks, integration settings, and verbose logs. It must not resolve
inside the Agent-OS root, and portable files must not depend on a symlink to
it. See library/guides/backup-and-restore.md before backing it up.

## Compatibility

schema_version in agent-os.yaml governs the instance contract. Readers must
stop and explain when they encounter a higher unsupported version. Migration
must preserve the old files until the new instance passes the restore and
generic-agent checks.
