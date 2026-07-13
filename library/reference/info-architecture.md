# Information Architecture

Agent-OS is the portable working surface and operating-state layer for agent-assisted work. External services remain optional systems of record rather than prerequisites.

## Source-of-truth boundaries

| Surface | Owns |
| --- | --- |
| `desk/` | Project binders and their durable artifacts |
| `areas/` | Long-lived responsibilities, commitments, and priorities |
| `state/` | Resumable workstreams, lifecycle receipts, and boundary handoffs |
| `library/` | Reusable guides, templates, references, and optional helpers |
| `memory/` | Curated decisions, corrections, reviews, and portable lessons |
| External local state | Credentials, raw transcripts, caches, indexes, locks, and logs |

The detailed state contract is in [the state protocol](../../docs/state-protocol.md).

## External systems

Use the system that genuinely owns the information:

- project tracker: shared tickets and team delivery status;
- shared document service: documents other people directly edit;
- source repository: code and repository-specific engineering truth;
- Agent-OS: private drafting, synthesis, durable personal context, and agent operating state.

Link to external truth; do not mirror its changing status into several files. Private integration configuration belongs under the instance’s external local-state directory, never in runtime adapter directories or an ignored folder inside a cloud-synced instance.

## Context loading

Load progressively:

1. `AGENTS.md` and `agent-os.yaml` for the protocol and instance identity.
2. The relevant area, binder, and active workstream manifests.
3. Only the artifacts needed for the current task.
4. Receipts, handoffs, reviews, and deeper history only when evidence is needed.

This keeps current truth small and prevents historical activity from crowding out the work.
