---
name: research
description: Conduct bounded research when the user asks to investigate, compare, audit, verify, or recommend based on evidence. Search local context first, use current primary sources when needed, and separate fact from inference.
---
<!-- Generated from .agents/skills/research/SKILL.md; source-sha256: 2b206335f3fa3b9f41ff4d90a73f0cc7f62beb9c19ebf17ac84ce09926cc20df. -->


# Research

1. Resolve the question, decision it informs, audience, freshness requirement, and stopping condition from the request and local files.
2. Search the owner binder, linked state, areas, library, and memory before external research.
3. Use primary and authoritative external sources for current or technical claims. Record access dates where future drift matters.
4. Triangulate disputed claims, expose uncertainty, and distinguish evidence, inference, and recommendation.
5. Synthesize around the decision: findings, implications, tradeoffs, recommendation, confidence, and open questions.

Return findings in the conversation by default. Persist them in the owner binder using `library/templates/research.md` only when requested or when the request explicitly asks for a research artifact. Never copy long source passages or expose private local context in web queries.
