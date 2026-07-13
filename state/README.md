# Portable State

This directory contains the small, human-readable operating state that lets
different agents resume work. It is part of the portable Agent-OS instance
and may be tracked with Git or synchronized by a file provider.

- workstreams/ contains canonical resumable snapshots.
- receipts/ contains immutable lifecycle evidence.
- handoffs/ contains optional boundary-transfer packets.

The canonical schema and write protocol live in docs/state-protocol.md.
Credentials, raw transcripts, indexes, caches, locks, and logs belong in the
external local-state directory, never here.
