# Backup and Restore

Agent-OS is portable because its durable operating surface is a normal folder.
Portability still needs proof: synchronization is not backup, receipts are not
recovery data, and Git is optional.

## What to back up

The portable backup unit is the entire Agent-OS root, including:

- agent-os.yaml and root guidance,
- areas/, desk/, library/, memory/, and state/,
- canonical .agents/ skill sources,
- generated runtime adapters when present.

The standard portable backup excludes .git, and restore never depends on it.
If Git history needs separate preservation, use a Git-aware backup beside the
portable Agent-OS backup.

Machine-local state is a separate privacy domain. It may contain credentials,
raw transcripts, caches, indexes, locks, and logs. Do not include it in a
normal portable backup. If local state must be preserved, back it up
separately with encryption, explicit retention, and secret-aware access
controls.

## Backup requirements

A useful backup is:

- outside the live Agent-OS root,
- outside the same synchronized folder,
- timestamped or otherwise versioned,
- complete rather than a collection of hand-picked files,
- readable without a proprietary agent runtime,
- periodically tested through restore.

Keep at least one copy on storage whose deletions do not automatically mirror
the live sync provider.

## Create a portable backup

1. Stop active writers and let synchronization finish.
2. Confirm no conflicted copies or partial placeholders are present.
3. Record the current instance ID and important active workstream revisions.
4. Copy the complete Agent-OS root to a new timestamped directory or archive
   outside the live root.
5. Exclude external local state unless you are performing the separate,
   encrypted local-state backup.
6. Open several files from the backup, including agent-os.yaml, one binder,
   one active workstream, and its newest receipt.
7. Record the backup location and verification somewhere outside the live
   instance.

The repository includes a standard helper that excludes Git, scratch, and
common caches; rejects symlinks, sensitive filenames, credential-like content,
raw transcript paths, and case-insensitive path collisions; enforces a
destination outside the portable root; writes a manifest of file sizes and
SHA-256 hashes; and creates a checksum sidecar:

~~~bash
python3 library/scripts/agent_os_backup.py create --root . --destination "$HOME/Agent-OS Backups"
~~~

The command prints the new archive path. Verify that exact archive before
depending on it:

~~~bash
python3 library/scripts/agent_os_backup.py verify "/path/to/agent-os-backup-YYYYMMDDTHHMMSSZ-id.tar.gz"
~~~

Finder, Explorer, or another trusted copy/archive tool remains a valid manual
alternative. Whatever method you use must meet the backup requirements above.

## Restore test

Test restores periodically and before a migration or release:

1. Choose a new empty destination outside the live instance. Include spaces
   in the path at least once to catch quoting assumptions.
2. Restore the complete portable backup.
3. Do not copy .git if the goal is the Gitless acceptance test.
4. Confirm agent-os.yaml parses as plain YAML and its portable root exists.
5. Read AGENTS.md through docs/generic-agent-guide.md.
6. Open each workstream and validate required fields, exactly six sections,
   relative links, and either one next action or the exact closed sentinel.
7. Confirm referenced binders and artifacts exist.
8. Check that receipts are readable and that no credential, raw transcript,
   hostname, or absolute-path residue is present.
9. Ask a generic file-capable agent to summarize one project and active
   workstream without runtime-specific skills.
10. Create a disposable test workstream update and receipt in the restored
    copy, then verify the original instance did not change.

The standard helper verifies the archive and checksum again, rejects path
traversal, and requires an empty destination:

~~~bash
python3 library/scripts/agent_os_backup.py restore "/path/to/agent-os-backup-YYYYMMDDTHHMMSSZ-id.tar.gz" --destination "/tmp/Agent OS Restore Test"
python3 "/tmp/Agent OS Restore Test/library/scripts/agent_os_doctor.py" --root "/tmp/Agent OS Restore Test" --strict
~~~

A backup is not verified until this restore succeeds.

## Restore for real use

1. Stop every writer to the damaged or old instance.
2. Preserve the current damaged tree separately; do not overwrite the only
   forensic copy.
3. Restore the selected backup to an empty path.
4. Check for any newer valid artifacts that must be manually reconciled from
   the preserved tree.
5. Give the restored copy a new instance ID and local-state key if it will
   coexist with the original.
6. Reconnect synchronization only after local validation passes.
7. Recreate runtime-local credentials and integrations from their true secret
   source; never infer them from portable files.
8. Run the restore test above.

## Recovery limits

- Receipts may help explain transitions but cannot reconstruct document
  bodies.
- Handoffs may orient an agent but cannot replace a canonical snapshot.
- Sync history may be useful but is controlled by the provider and is not the
  only backup.
- Git history may aid recovery when present but is not part of the Agent-OS
  runtime contract.
