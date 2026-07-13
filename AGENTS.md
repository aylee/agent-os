# Agent-OS

Agent-OS is a public, filesystem-first starter for agent-assisted knowledge
work. Claude Code, Codex, and generic file-capable agents operate the same
portable state. Git and external integrations are optional.

## First reads

1. README.md for public orientation.
2. agent-os.yaml for instance identity and state configuration.
3. docs/agent-guide.md for detailed routing.
4. docs/state-protocol.md before creating or changing operating state.
5. library/guides/maintainer-workflow.md for repo-wide maintenance or release
   work.

## Instruction precedence

- The nearest AGENTS.md governs files beneath it.
- AGENTS.md and neutral docs own policy.
- Skills own procedures and must defer to the nearest repo policy.
- CLAUDE.md is only a runtime shim.
- When instructions conflict, preserve user data and ask before destructive
  action.

## Progressive disclosure

Load the smallest useful context:

| Topic | Read first |
| --- | --- |
| Named project | desk/<project>/BINDER.md |
| Current execution | The binder-linked state/workstreams/<slug>/WORKSTREAM.md |
| Priorities or commitments | areas/<area>/ |
| Writing preferences | library/reference/me.md and writing-guide.md |
| Prior rationale | memory/decisions/ |
| State mechanics | docs/state-protocol.md |
| Generic runtime operation | docs/generic-agent-guide.md |

Do not recursively ingest desk, memory, state, or library.

## Owner-of-record invariants

- desk/ holds binders and project artifacts. Every active project directory
  has a BINDER.md.
- areas/ holds durable domain context, plans, and commitments.
- state/workstreams/ is the sole owner of resumable execution state and one
  next action; a closed workstream uses `None — closed.` instead.
- state/receipts/ is immutable best-effort evidence, never current state.
- state/handoffs/ is optional and boundary-only.
- memory/ holds curated decisions, corrections, reviews, and portable lessons.
- Credentials, raw transcripts, indexes, caches, locks, and logs live in the
  external local-state path derived from agent-os.yaml.

Never duplicate current status across a binder, workstream, handoff, and
memory file. Link to the owner instead.

## State writes

Agent-OS v1 is sequential single-active-writer:

- Read and re-check the workstream revision before writing.
- Stop if the revision changed; never silently merge or overwrite.
- Increment revision once and leave exactly one next action, or the exact
  `None — closed.` sentinel when closing the workstream.
- Create a uniquely named immutable receipt after a successful transition.
- Preserve every cloud-conflicted copy and follow
  library/guides/cloud-sync.md.

Git is optional. Core workflows must still work when .git and the Git
executable are absent.

## Public and privacy guardrails

- Keep shipped examples coherent, fictional, and free of personal data.
- Use only workspace-relative paths in portable files.
- Do not write secrets, raw transcripts, prompts, tool arguments, hostnames,
  or private URLs to portable state or receipts.
- Setup must preview replacement of demo content and must not overwrite global
  runtime settings or unowned skills.
- External systems are optional context, never the only home of portable
  operating truth.

## Working style

- Define the observable done state before editing.
- Make the smallest change that satisfies it.
- Do not refactor, rename, or reformat unrelated material.
- Ask before deleting files, replacing divergent state, moving whole binders,
  publishing externally, rewriting history, or removing examples.
- Report verification that ran and anything that could not run.

## Verification

Run:

~~~bash
python3 library/scripts/agent_os_doctor.py --strict
python3 library/scripts/audit_public_hygiene.py
~~~

When Git is present, also run git diff --check. For state changes, validate the
required schema and relative links described in docs/state-protocol.md.
