# Maintainer Hygiene

The public Agent-OS starter must remain polished, fictional, portable, and
free of setup residue or private machine state.

Use this guide with library/guides/maintainer-workflow.md.

## Run the audit

From the repository root:

~~~bash
python3 library/scripts/audit_public_hygiene.py
~~~

The script exits non-zero when it finds objective public-hygiene problems.
When Git is present, also run git diff --check.

## Public-content rules

- Shipped examples under areas/, desk/, state/, and memory/ form one coherent
  fictional workspace.
- Real names, companies, private URLs, credentials, hostnames, absolute paths,
  raw transcripts, and private integration output do not belong in tracked
  public content.
- Templates and explicitly setup-owned starter files may contain obvious
  placeholders; finished examples may not.
- agent-os.yaml contains a fictional demo identity and a non-secret local
  state key.
- Portable state uses relative paths and contains no tool arguments, prompts,
  or document-body copies in receipts.

## Demo structure

Review these together when the fictional story changes:

- areas/work/AREA.md and planning files,
- active and completed project binders,
- shipped workstream snapshots,
- example decisions or reviews.

Every active project directory with Markdown artifacts needs BINDER.md. Every
resumable workstream needs one canonical WORKSTREAM.md with the exact state
contract.

## Intentional generic surfaces

Keep placeholder allowlists narrow. Valid examples include:

- reusable files in library/templates/,
- secret-free integration examples,
- library/reference/me.md before personalization,
- setup workflow instructions that must show field placeholders literally.

Adding an allowlist path changes the public contract. Prefer a single file to
a broad directory and update the audit plus this guide together.

## State hygiene

For every shipped workstream:

- required frontmatter is present,
- exactly six canonical sections exist,
- revision and timestamps are coherent,
- binder and plan references are relative or null,
- there is exactly one next action, or the exact closed sentinel,
- current status is not duplicated into a binder or handoff.

Receipts use unique filenames and contain only transition summaries.
Handoffs are revision-anchored and exist only for genuine boundaries.

## Privacy review

Before release, search tracked and non-ignored files for:

- home-directory paths,
- email addresses and access tokens,
- common secret formats,
- local hostnames and device names,
- private company or client names,
- raw transcript markers,
- integration URLs,
- cloud-conflicted-copy filenames.

Review findings manually; a pattern match is not proof of leakage, and a
passing scanner is not proof of safety.

## When to run it

Run the audit before:

- merging onboarding, setup, state, skill, or demo-content changes,
- importing a pattern from another external source,
- publishing a release ZIP or template refresh,
- renaming the repository or changing public identity,
- testing backup/restore fixtures.

The release ZIP must also pass a Gitless generic-agent orientation and restore
test.
