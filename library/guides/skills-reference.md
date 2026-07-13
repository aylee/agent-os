# Skills Reference

Agent-OS skills accelerate the filesystem protocol; they are not the protocol itself. Claude and Codex use the same canonical instructions from `.agents/skills/`. Any other file-capable agent can follow `AGENTS.md` and [the generic agent guide](../../docs/generic-agent-guide.md) manually.

## Invocation policy

- **Implicit allowed** skills have precise natural-language triggers. A person
  may still invoke them by name.
- **Explicit-only** skills begin a deliberate operating ritual. Invoke one by
  name, such as `$closeout` in Codex or `/closeout` in Claude.
- Internal state and runtime procedures stay in guides or skill references rather than appearing as extra top-level skills.

Invocation controls discovery, not authority. The manifest records `effects`
separately from `confirmation`: a model may select a writing skill when the
request clearly asks for that artifact, but selection alone never authorizes
an unrequested write, external action, or destructive change.

`effects` declares the surfaces a skill may touch; it is not a permission
grant. `confirmation` uses these policies:

- `not-required` for read-only work;
- `required-if-not-explicitly-requested` for a write already implied by the
  user's requested outcome;
- `preview-required` for setup;
- `per-effect-preview-required` for closeout's independently authorized
  state, history, and external effects;
- `explicit-invocation` for the persisted weekly-review ritual.

| Skill | Class | Purpose |
| --- | --- | --- |
| `doctor` | Implicit allowed | Diagnose state, links, privacy boundaries, cloud conflicts, and runtime drift. |
| `open` | Implicit allowed | Open a binder and resume its canonical workstream. |
| `recent` | Implicit allowed | Find recent work from receipts and metadata without requiring Git. |
| `shape` | Implicit allowed | Frame a complex request before acting. |
| `grill` | Implicit allowed | Stress-test one material decision at a time; never implement while grilling. |
| `research` | Implicit allowed | Run bounded, evidence-backed research. |
| `editor` | Implicit allowed | Make a bounded edit while preserving facts and intent. |
| `desk` | Implicit allowed | Run the full cross-project orientation ritual. |
| `morning` | Implicit allowed | Produce the daily briefing. |
| `brief` | Implicit allowed | Write or revise a project brief. |
| `spec` | Implicit allowed | Write or revise a product specification. |
| `rfc` | Implicit allowed | Write or revise a proposal for debate. |
| `decision` | Implicit allowed | Record a durable decision and rationale. |
| `handoff` | Implicit allowed | Create a packet for a clearly requested continuation boundary. |
| `setup` | Explicit-only | Preview and personalize an instance without changing global agent settings. |
| `closeout` | Explicit-only | Preview and close or park a unit of work. |
| `weekly-review` | Explicit-only | Persist the weekly review and reconcile priorities. |

“Explicit-only” controls skill discovery; it does not grant extra authority.
Every skill must still respect repository instructions, the user’s request,
and approval boundaries.

## Why this split

The dividing line is not read versus write. It is whether ordinary language
states an unambiguous outcome with a bounded effect.

- `brief`, `spec`, `rfc`, `decision`, and `handoff` are implicit-allowed
  because requests such as "write a brief" or "hand this to another agent"
  already name the artifact and scope. Their near-miss rules keep adjacent
  intents separate, and confirmation metadata still blocks an unrequested
  write.
- `desk` and `morning` are implicit-allowed because they are read-only views
  with distinct breadth.
- `setup` stays explicit-only because it introduces personal data and can
  replace starter identity across many files.
- `closeout` stays explicit-only because it changes lifecycle state and may
  fan into separately authorized history or external effects.
- `weekly-review` stays explicit-only because the ritual intentionally writes
  a durable review and next plan; a casual request to summarize the week
  should not persist those changes.

This keeps useful skills discoverable without turning a trigger classifier
into an authority system.

## The core loops

### Resume and act

1. `open` loads the project binder and linked workstream.
2. The agent reads only the artifacts needed for the next action.
3. A meaningful state transition updates the workstream and creates a receipt.
4. `$closeout` parks or closes the unit deliberately.
5. `$handoff` is added only if work crosses a real boundary.

### Shape and communicate

1. `shape` establishes the problem and desired outcome.
2. `grill` resolves a remaining decision tree when needed.
3. `research`, `brief`, `spec`, or `rfc` produces the appropriate artifact.
4. `editor` makes the final bounded clarity pass.
5. `decision` preserves a settled choice and its rationale.

### Reflect

- `morning` is a short daily synthesis.
- `desk` is the fuller cross-project orientation.
- `$weekly-review` compares intended and actual outcomes, then updates direction without deleting evidence.

## Canonical source and adapters

- Edit only `.agents/skills/<name>/SKILL.md` and `library/skills/manifest.json`.
- Regenerate metadata and Claude projections with:

  ```bash
  python3 library/scripts/sync_skill_adapters.py --write
  ```

- Check drift with `--check` and run `python3 library/scripts/agent_os_doctor.py --root .`.
- The generator removes only adapters named in its previous managed manifest. It never deletes unowned global or project skills.
- Do not add symlink-dependent adapters, absolute machine paths, sibling-skill dependencies, or private integration configuration.

## Design provenance

The invocation split, progressive-disclosure discipline, and one-question
grilling pattern were informed by the public skill collections from
[Matt Pocock at `66898f6`](https://github.com/mattpocock/skills/tree/66898f60e8c744e269f8ce06c2b2b99ce7660d5f)
and
[Dillon Mulroy at `8a10f56`](https://github.com/dmmulroy/skills/tree/8a10f56abf86dc52e8209e5f61fffa6951402974).
Agent-OS reimplements the workflows around its own portable state contract;
it does not vendor either collection into the default profile.

Evaluation method, collision boundaries, and dated forward-test results live
in [the skill evaluation record](../../docs/skill-evaluation.md).
