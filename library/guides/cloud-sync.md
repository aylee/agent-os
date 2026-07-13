# Cloud Sync

Agent-OS can live in Dropbox, Google Drive, iCloud Drive, or another
filesystem synchronization service. The files remain portable, but sync
providers are not transactional databases and cannot coordinate simultaneous
agent writes.

## Supported model

Agent-OS v1 supports sequential single-active-writer use:

- one device and one runtime writes a workstream at a time,
- the folder is fully available locally before work starts,
- synchronization finishes before the writer changes,
- conflicting copies are preserved and reconciled manually.

Simultaneous or offline edits to the same workstream are unsupported. Agent-OS
does not auto-merge snapshots, use last-writer-wins, or infer truth from the
newest modification time.

Different writers may work on unrelated artifacts, but should still avoid
updating the same binder, workstream, or shared index concurrently. Receipts
are exclusively created files with unique names so independent writers do not
append to one shared log.

## Before a session

1. Confirm the sync client is running and reports the Agent-OS folder current.
2. Make required files available offline. A streamed placeholder is not a
   readable artifact.
3. Check for provider-created conflict names such as "conflicted copy,"
   duplicate WORKSTREAM files, or unexpected suffixes.
4. Read the current workstream revision.
5. If another writer may still be active, stop and coordinate before writing.

If the provider cannot report sync status reliably, wait until file activity
has settled and inspect the target files directly.

## During a session

- Follow the revision comparison in docs/state-protocol.md.
- Do not leave a snapshot open in multiple editors.
- Prefer atomic replacement when the runtime supports it.
- Keep credentials and raw transcripts in external local state, not the
  synchronized folder.
- Do not use symlinks to machine-local state; their targets will not be
  portable.

## Switching devices or runtimes

1. Finish the current snapshot update.
2. Re-read it and verify the new revision.
3. Create its unique receipt.
4. Wait for the provider to finish uploading.
5. On the receiving device, wait for download and confirm the same revision
   and receipt are present.
6. Start the receiving writer only after those checks pass.

A handoff is optional. Create one only when continuation needs information
that is not already clear from the canonical workstream and linked artifacts.

## Conflict recovery

When a provider creates divergent copies:

1. Stop all writers.
2. Make an out-of-band backup of every divergent file before editing.
3. Preserve filenames and metadata long enough to identify each branch.
4. Read each snapshot's ID, revision, updated_at, verification, and artifact
   references. Do not choose a winner based only on time.
5. Compare the actual work and validate referenced artifacts.
6. Ask the owner to resolve any semantic conflict or destructive choice.
7. Take the highest preserved parent revision and write one reconciled
   canonical WORKSTREAM.md at exactly that revision plus one.
8. Create a `reconcile-conflict` receipt whose `parent_revision` is that
   highest parent. Its compact body may list the other preserved revision
   numbers; the out-of-band backup retains the actual divergent files.
9. Keep divergent originals in the out-of-band backup. Remove provider
   conflict files from the live workspace only after owner confirmation.
10. Let synchronization complete before resuming work.

If only a receipt conflicts, retain both when their event IDs differ. If the
same event ID has different contents, treat that as corruption and preserve
both for investigation.

## Provider placeholders and partial files

A file that exists in a directory listing may still be an online-only
placeholder. Before relying on it:

- open and read the complete file,
- verify required frontmatter and final section,
- confirm relative artifact links resolve,
- reject zero-byte or truncated copies.

Never update a partial snapshot. Make the complete folder available offline
first.

## Sync is not backup

Deletion, corruption, or a bad overwrite can synchronize to every device.
Maintain independent, versioned snapshots outside the synchronized root.
Follow library/guides/backup-and-restore.md.
