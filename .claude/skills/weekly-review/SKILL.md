---
name: weekly-review
description: Run the deliberate weekly review ritual when the user explicitly invokes it. Persist a durable review, reconcile priorities and commitments, and preserve history without depending on Git or deleting source records.
disable-model-invocation: true
---
<!-- Generated from .agents/skills/weekly-review/SKILL.md; source-sha256: 89f512e0e4b02895cbaa104336aa892892f6f499e47c175e550655d4af23efd2. -->


# Weekly review

1. Read the week’s receipts, active and newly closed workstreams, project binders, decisions, weekly plan, commitments, and backburner.
2. Compare planned versus actual work. Distinguish outcomes from activity and surface unplanned work, carried work, stale state, and missing evidence.
3. Identify corrections or recurring patterns. Propose system changes, but do not rewrite skills or policy without explicit approval.
4. Ask for next week’s priorities and reconcile them with open commitments and workstream next actions.
5. Always write `memory/reviews/YYYY-WNN.md`, whether or not Git exists. Update weekly plans without deleting prior reviews, corrections, or backburner history; use status/tombstones where needed.
6. Do not create receipts for review or planning documents. If the review also changes a workstream, create a receipt only for that workstream revision transition.

Git may provide supplemental evidence or an optional commit after authorization. It is never the reason history is safe to delete.
