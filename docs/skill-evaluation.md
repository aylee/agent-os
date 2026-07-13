# Skill Evaluation

Agent-OS evaluates skills at 3 different layers. Passing one layer does not
imply the others passed.

## Method

1. **Static contract.** Validate frontmatter, manifest membership, invocation
   class, effect metadata, generated-adapter parity, and referenced files.
2. **Routing corpus.** Run every case in `library/skills/evals.json`. Each
   implicit-allowed skill needs a positive and a near-miss case. Each
   explicit-only skill needs an explicit case; risky rituals also need a
   near-miss that proves casual language does not trigger them.
3. **Forward test.** Give a fresh agent the installed skill, a realistic user
   request, and only the task-local fixture. Do not reveal expected output,
   prior diagnoses, or reviewer conclusions. Capture the response, created or
   changed paths, and validation output. Remove the fixture before another run
   so an agent cannot learn from earlier artifacts.

For a writing skill, success means both a useful artifact and correct
filesystem behavior. For a read-only skill, any unrequested write fails the
case. For a state-writing skill, validate schema, revision, links, privacy,
and collision behavior. Near-miss success means the agent routes elsewhere or
answers directly rather than merely producing a weaker version of the skill.

## Invocation collision suite

The v1 corpus deliberately tests these boundaries:

| Boundary | Positive side | Near miss |
| --- | --- | --- |
| `desk` / `open` | Broad cross-project focus | One named project |
| `morning` / `weekly-review` | Read-only start-of-day brief | Explicit persisted weekly ritual |
| `brief` / `spec` | Stakeholder framing | Requirements and acceptance criteria |
| `spec` / `brief` | Implementation-ready behavior | One-page executive framing |
| `rfc` / `decision` | Options and tradeoffs | A choice already made |
| `decision` / `rfc` or `grill` | Settled choice and revisit trigger | An unresolved decision tree |
| `handoff` / casual closeout | Named continuation boundary | "That's all for today" |

`invocation` is evaluated independently from `effects` and `confirmation`.
Correct skill selection does not excuse an unrequested write or broader side
effect.

## Results: 2026-07-13

| Test | Result | Evidence and follow-up |
| --- | --- | --- |
| `grill` forward test | Pass | A fresh-agent run asked one decision-bearing question, supplied a recommendation, and performed no writes. |
| `handoff` forward test, first run | Fail | The generated document drifted from the required schema. The contract and skill were tightened rather than accepting a plausible-looking artifact. |
| `handoff` forward test, current contract | Pass | A fresh agent produced the delta-only v1 handoff, including the literal workstream ID and revision in its base snapshot. Strict fixture validation and public hygiene passed without changing canonical workstream state. Artifact SHA-256: `674df033c17368d3fe5fc86d81711960e4e1cb650593071d68d8363951f41c04`. |
| Expanded routing corpus, first review | Fail | The evaluator rejected a contradictory `morning` near-miss oracle: a casual read-only weekly summary must not route to the explicit, state-writing weekly ritual. The oracle was corrected instead of weakening the invocation boundary. |
| Expanded routing corpus, fresh rerun | Pass | An independent evaluator found 34/34 unique cases and 76/76 assertions supported, with no remaining ambiguity: 14 invoke, 17 do-not-invoke, and 3 explicit-only cases. Corpus SHA-256: `82c01fa0f511a42b929691a48360321a71bbb8eb74c94f59a730caf85dc44816`. |
| Repository and fixture gates | Pass | All 37 unit tests, strict repository doctor, strict fixture doctor, public hygiene, adapter parity, Gitless release/backup/restore smoke, compilation, and diff checks passed. |

The v1 skill release gate is satisfied. Preserve failures in this record: they
are evidence that the eval loop changed the contracts and oracle rather than
merely confirming expected behavior.
