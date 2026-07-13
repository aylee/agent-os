# Generic Agent Guide

Agent-OS has first-class adapters for Claude Code and Codex, but its core is a
filesystem protocol. Any agent that can read and write files can operate an
instance without understanding runtime-specific skills.

## Start

From the Agent-OS root:

1. Read AGENTS.md.
2. Read agent-os.yaml.
3. Read only the smallest relevant context from the routing table below.
4. State which file owns the current truth before changing anything.

| Need | Read first |
| --- | --- |
| A named project | desk/<project>/BINDER.md |
| Current execution state | Linked state/workstreams/<slug>/WORKSTREAM.md |
| Priorities or commitments | areas/<area>/ |
| Writing preferences | library/reference/me.md and writing-guide.md |
| A past rationale | memory/decisions/ |
| State mechanics | docs/state-protocol.md |

Do not recursively read the entire workspace. Progressive disclosure is part
of the protocol: load an entry point, follow only relevant links, and stop
when enough context exists to do the requested work.

## Intent routing

Use the user's outcome, not runtime-specific command syntax:

| User intent | Exact route | Default effect |
| --- | --- | --- |
| "Open" or resume one named project | Read its binder, then its linked workstream | Read only |
| "What's on my plate?" or "What should I focus on?" | Read area plans and commitments, then active binders and linked workstreams | Read only |
| Morning or start-of-day brief | Read current plan, commitments, and active workstream metadata | Read only |
| Shape a fuzzy request | Read only the named owner context; return problem, done state, constraints, and next move | Read only |
| "Grill me" | Ask one decision-bearing question at a time; recommend a default | Read only |
| Draft a brief, spec, RFC, research note, or decision | Resolve the owner binder, read the matching template, write the artifact there | Workspace write; no receipt for the document |
| Hand work to another agent or runtime | Reconcile the canonical workstream, then create a delta-only handoff | Workstream receipt only if its revision changes |
| Deliberately close or park work | Preview the state transition, update the workstream, then create its receipt | Explicit state write |
| Run the weekly review | Read reviews, plans, commitments, binders, and workstreams; write the dated review and next plan | Explicit workspace write; no document receipt |
| Personalize a template instance | Follow `docs/setup-contract.md` | Preview, then confirmed workspace writes |

If a phrase is ambiguous between routes, choose the smaller read-only route
or ask one material question. Invocation never grants permission for an
external write, publication, deletion, or unrelated mutation.

## Work on a project

When the user names a project:

1. Find its binder and read BINDER.md.
2. Follow its linked active workstream, if any.
3. Keep durable project artifacts in that binder.
4. Keep current execution state only in the workstream snapshot.
5. Read area or memory files only when the binder points to them or the task
   requires that context.

If no binder exists, ask before creating a durable project. For one-off
answers, work in conversation rather than scaffolding new folders.

## Resume a workstream

Read the whole WORKSTREAM.md and report:

- the objective,
- the current truth,
- unresolved decisions,
- latest verification,
- and the one next action.

Confirm that referenced artifacts exist. A handoff can accelerate orientation,
but the workstream snapshot always wins when they disagree.

## Update state

Follow docs/state-protocol.md exactly:

- one active writer,
- compare the revision immediately before writing,
- never silently merge a changed snapshot,
- increment the revision once,
- leave exactly one next action, or `None — closed.` for a closed workstream,
- create a uniquely named receipt after a successful workstream transition.

If the runtime cannot safely write or the folder is still syncing, stop after
reporting what should change. Do not trade data safety for apparent progress.

## Handle a boundary

Create a handoff only when another agent, runtime, machine, or context window
will continue the work. Use library/templates/handoff.md. Record boundary
delta and artifact pointers rather than copying current truth, decisions,
verification, or next action. Remove sensitive details and anchor the handoff
to the exact workstream revision.

The receiving agent reads the canonical snapshot first. If the handoff is
still relevant, it may use it and create a consume-handoff receipt. It does
not edit the handoff.

## Memory

Memory is curated, not a transcript dump.

- memory/decisions/ records durable decisions and rationale.
- memory/corrections/ records reusable corrections.
- memory/reviews/ records periodic reflection.
- Portable session exports are outside the Agent-OS v1 contract. Keep both raw
  and automatically summarized session material in external local state.

Do not copy chat logs, hidden chain-of-thought, credentials, or private tool
output into memory, state, or receipts. Machine-local transcripts belong in
the external local-state location described by docs/state-protocol.md.

Promote a durable decision, correction, review, or reusable lesson manually
after reviewing it; do not treat a generated session summary as portable
memory.

## Git and integrations

Git is optional. Use it when present and requested, but never make it a
precondition for reading, writing, reviewing, closing, backing up, or
restoring an instance. File modification times are a fallback signal, not a
source of truth.

Notion, Slack, issue trackers, and other integrations are optional context.
The portable filesystem must remain understandable when every integration is
offline. Never store integration credentials in the Agent-OS root.

## Safety defaults

- Ask before deleting, overwriting divergent state, publishing externally,
  moving whole binders, or replacing fictional demo content.
- Preserve cloud-conflicted copies.
- Use workspace-relative paths in portable files.
- Keep examples fictional and public-safe.
- Prefer the smallest reversible change that satisfies the request.
- Report any verification you could not run.
