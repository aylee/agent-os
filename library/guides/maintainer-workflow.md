# Maintainer Workflow

Agent-OS is a public, filesystem-first starter for people who work with AI
agents. This guide is the canonical workflow for repo-wide maintenance,
portable pattern review, audit, and release.

The public repository must stand on its own. Private source-workspace context
may inspire a pattern but cannot be required to understand, operate, or
maintain Agent-OS.

## Maintainer source-of-truth map

- README.md owns public positioning and quickstart.
- AGENTS.md owns the compact cross-runtime contract.
- docs/agent-guide.md owns detailed routing.
- docs/state-protocol.md owns portable-state schemas and write behavior.
- library/guides/maintainer-workflow.md owns this maintenance loop.
- library/guides/maintainer-hygiene.md owns public-content checks.
- state/workstreams/ owns resumable maintainer execution state.
- memory/decisions/ owns durable rationale when the diff is not enough.

Do not leave a durable maintainer decision only in a runtime plan, chat, or
handoff.

## Canonical maintenance loop

1. Read README.md, AGENTS.md, agent-os.yaml, and the relevant canonical guide.
2. Open or create a workstream only when the change spans sessions or agents.
3. Define the public outcome and observable done state.
4. Route each change to its owner of record.
5. Update neutral policy before generated runtime adapters.
6. Run objective hygiene, state, link, adapter, and diff checks.
7. Test core behavior without Git and with a generic file-capable agent.
8. Update the workstream snapshot and create a receipt for that revision transition.
9. Commit, push, tag, or publish only when explicitly requested.

A maintainer unable to explain a change from this repository alone has not
finished the public adaptation.

## Porting from another source

Treat external repositories as evidence and pattern sources, never silent
policy owners.

Classify each candidate:

- port now,
- port after rewrite,
- keep external,
- or reject.

Ask:

1. What public Agent-OS problem does it solve?
2. Is the value in the pattern, example, or exact implementation?
3. Which public file should own the result?
4. What identity, path, runtime, integration, or private-history assumptions
   must be removed?
5. Does it work without Git and without the source repository?
6. What is the smallest useful version?
7. What objective test proves it landed safely?
8. What license or attribution obligations apply?

Reimplement an idea rather than copying text when provenance or licensing is
unclear.

## Portable patterns

Usually portable after review:

- filesystem routing and owner-of-record rules,
- progressive-disclosure guidance,
- runtime-neutral skill procedures,
- generic templates and state schemas,
- safe read-only validators,
- fictional examples rewritten for the public profile.

Usually requires substantial adaptation:

- personal preferences or company cadence,
- hard-coded home-directory paths,
- Git-only workflows,
- Claude- or Codex-specific assumptions,
- mandatory integrations,
- session export and global runtime installation,
- macOS services or privileged machine setup.

Never port directly:

- credentials, private links, client or company data,
- raw personal transcripts and memory,
- unredacted working notes,
- runtime caches and indexes,
- code that deletes or overwrites unowned global configuration.

## State during maintenance

Use state/workstreams/<slug>/WORKSTREAM.md as the sole resumable snapshot.
Keep only the six canonical sections and exactly one next action.
For a closed workstream, use the exact `None — closed.` terminal sentinel
instead.

Use receipts for workstream-transition evidence. Create a handoff only for a real agent,
runtime, machine, or context boundary. Do not generate a next-session brief at
every closeout and do not create a state archive.

## Change review

Review at the risk level of the change:

- identity/docs: stale names, links, public story, runtime claims,
- state: schema, concurrency, conflict recovery, privacy, restore,
- skills: trigger precision, invocation class, permissions, references,
  generated parity, provenance,
- setup/install: previews, non-destructive ownership, global settings,
- cloud sync: partial files, conflict preservation, no last-writer-wins,
- release: ZIP operation without .git, paths with spaces, clean demo content.

Keep unrelated cleanup out of the same change.

## Verification

Minimum:

~~~bash
python3 library/scripts/agent_os_doctor.py --strict
python3 library/scripts/audit_public_hygiene.py
~~~

When Git is available:

~~~bash
git diff --check
~~~

The doctor validates required files, local links, portable state, cloud
conflict names, and runtime adapters without requiring Git or third-party
packages. A check named in public documentation must exist and be safe to run.

Manual acceptance:

- A generic agent reads AGENTS.md, opens a binder and linked workstream, and
  reports the correct next action.
- The same agent updates a disposable restored copy and creates a valid
  receipt.
- The workflow succeeds with .git absent.
- Cloud-conflicted copies are preserved rather than silently reconciled.
- Portable files contain no credentials, raw transcripts, hostnames, or
  absolute paths.

## Release workflow

1. Freeze writers and create an out-of-band backup.
2. Confirm the public name Agent-OS and agent-os identifiers are current.
3. Keep predecessor names and retired state-path terms only in
   migration/history material.
4. Run all objective checks and review generated adapters.
5. Build a release copy without caches, secrets, private config, local state,
   or .git.
6. Restore that copy into an empty path containing spaces.
7. Run the generic-agent and supported-runtime smoke tests.
8. Confirm the fictional profile remains coherent.
9. Publish a release ZIP and GitHub template/fork path only after explicit
   authorization.

The public distribution is a one-time copy, ZIP, or fork. Agent-OS v1 does not
ship an automatic updater, managed core, profile manager, daemon, or
subscription service.

Build and verify the ZIP with the standard-library helper, writing outside
the live instance:

~~~bash
python3 library/scripts/build_release.py build --root . --destination "/tmp/Agent-OS Release" --version v1.0.0
python3 library/scripts/build_release.py verify "/tmp/Agent-OS Release/agent-os-v1.0.0.zip"
python3 library/scripts/smoke_gitless.py
~~~

## Repository rename

The hosted repository rename is a separate external action:

1. Tag the final predecessor release before the rename.
2. Rename the hosted repository to agent-os.
3. Update remotes, badges, links, examples, and release metadata.
4. Publish library/guides/migrating-from-work-os.md.
5. Verify redirects without relying on them as the only current link.

Do not claim the hosted rename is complete until it has actually succeeded.
