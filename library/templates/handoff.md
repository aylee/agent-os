---
schema_version: 1
handoff_id: "handoff-<unique-id>"
workstream_id: "ws-<stable-id>"
base_revision: 1
created_at: "YYYY-MM-DDTHH:MM:SSZ"
created_by_runtime: "generic"
target: "any"
---

# Handoff: <boundary and outcome>

## Boundary

<Why a new agent, runtime, machine, or context window is continuing.>

## Base Snapshot

- `state/workstreams/<slug>/WORKSTREAM.md` (`ws-<stable-id>`) at revision 1

## Boundary Delta

- <Only boundary-specific context not already owned by the workstream or a
  linked artifact. Write "None." when there is no delta.>

## Artifact References

- <workspace-relative path> — <why the receiver needs it>

## Risks and Approvals

- None known.

## Suggested Skills

- None required.

## Receiver First Action

Read state/workstreams/<slug>/WORKSTREAM.md and confirm revision 1 is still
current before acting.
