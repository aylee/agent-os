# Setup Contract

This contract makes first-run personalization reproducible without requiring
Git, a runtime-specific settings directory, or a network service. The setup
skill and generic agents follow the same preview-first transaction.

## Answers schema

The deterministic initializer accepts UTF-8 JSON with no comments and no
unknown fields:

~~~json
{
  "instance_name": "North Star OS",
  "profile_name": "product-lead",
  "owner_display_name": "Casey Morgan",
  "timezone": "America/Los_Angeles",
  "active_projects": [
    {
      "slug": "activation-redesign",
      "name": "Activation Redesign",
      "purpose": "Improve first-week activation without adding setup steps.",
      "started_at": "2026-07-13"
    }
  ]
}
~~~

`instance_name`, `profile_name`, `owner_display_name`, and `timezone` are
required non-empty strings. `timezone` is an IANA time-zone identifier.
`active_projects` is a required list and may be empty. Each project has exactly
`slug`, `name`, `purpose`, and `started_at`. The slug uses lowercase ASCII
kebab-case; `started_at` uses `YYYY-MM-DD`. Answers must not contain
credentials, private integration URLs, transcripts, or other secrets.

Python reads IANA zones from the operating system when available. Standard
Windows installations may not ship that database; if the initializer reports
that a valid IANA zone is unknown, install the Python `tzdata` package for the
same interpreter (`py -m pip install tzdata`) and rerun the preview. Setup
never installs it automatically.

## Deterministic normalization

Given the same complete preview token and answers, every runtime must propose
the same operations and bytes:

1. Trim leading and trailing whitespace from human-facing strings. Preserve
   capitalization and prose; reject line breaks and empty values.
2. Normalize `profile_name` to a lowercase ASCII slug by replacing each run
   outside `a-z0-9` with one hyphen and trimming edge hyphens.
3. Validate each supplied project slug against
   `^[a-z0-9]+(?:-[a-z0-9]+)*$` and reject duplicates. Never silently add a
   numeric suffix.
4. Sort projects by slug.
5. Derive each new binder ID as `binder-<project-slug>` and each new workstream
   ID as `ws-<project-slug>`. These are initial stable IDs, not path
   invariants; never change a workstream ID merely because its folder moves.
6. Derive the local-state key as `agent-os-<first-12-hex-digits-of-instance-id>`.
7. Set a new workstream's `created_at` and `updated_at` to its `started_at` at
   `T00:00:00Z`.
8. Sort the operation plan by workspace-relative destination path before
   hashing or rendering it.

The preview generates one UUID v4 for the instance. Its preview token is the
opaque value `<instance-uuid>.<sha256>`. The hash binds the normalized answers,
instance UUID, initializer contract version, and exact ordered operation plan.
It is an integrity check, not a secret and not authorization.

## Preview and apply

Preview is the default:

~~~bash
python3 library/scripts/initialize_instance.py --answers setup-answers.json
~~~

The preview reports the instance UUID and local-state key, then lists every
file it would create, replace, or leave unchanged. It reports preconditions
and the preview token but writes nothing.

Apply the exact preview:

~~~bash
python3 library/scripts/initialize_instance.py --answers setup-answers.json --apply --preview-token '<instance-uuid>.<sha256>'
~~~

Apply normalizes the answers again, reconstructs the plan using the UUID in
the token, compares the hash in constant time, and stops if any planned input
or destination changed after preview. A token does not override repository
policy or authorize deletion, publication, integration writes, or global
runtime changes.

The initializer may update only setup-owned identity files and create new
binders and workstreams from `library/templates/binder.md` and
`library/templates/workstream.md`. It never deletes fictional demo content,
overwrites a divergent file, installs skills, changes global runtime settings,
or writes credentials. Replacing demo content is a separate, explicitly
confirmed operation after a backup.

After apply, `agent-os.yaml` has `distribution.mode: instance` and
`instance.initialized: true`. Re-running with the same answers and token is
idempotent: it reports matching files and performs no writes. Finish by
running the doctor and opening each new binder through the generic workflow.

## Manual fallback

If the helper cannot run, an agent may perform the same normalized operation
plan manually. It must show exact destinations first, obtain confirmation,
create a backup, use the two templates, assign a fresh UUID v4, and validate
all relative links. Manual setup must follow the same ownership and deletion
boundaries even though it cannot issue a preview token.
