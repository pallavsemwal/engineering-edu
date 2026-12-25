# Architecture Decision Records

One short file per decision, numbered in order: `NNNN-short-title.md`.
Create one with `/new-adr <title>`. Never rewrite an accepted ADR: to change
a decision, write a new ADR that supersedes it and mark the old one "Superseded by NNNN".

| # | Title | Status |
|---|-------|--------|
| 0001 | [Technology stack](0001-technology-stack.md) | Accepted (default LLM model superseded by 0004, place of the tutor limit by 0010) |
| 0002 | [Use LangGraph for the tutor](0002-langgraph-for-tutor.md) | Accepted |
| 0003 | [Sell one-time passes, not subscriptions](0003-one-time-passes.md) | Accepted |
| 0004 | [Keep the AI model swappable](0004-swappable-ai-models.md) | Accepted |
| 0005 | [AI can draft Problems, but a teacher approves each one](0005-ai-drafted-questions.md) | Accepted |
| 0006 | [Put Mastery behind an interface](0006-pluggable-mastery-model.md) | Accepted |
| 0007 | [Make all content replaceable, in Content Sets](0007-replaceable-content-sets.md) | Accepted |
| 0008 | [Keep tutor conversations in our own tables](0008-tutor-state-in-our-tables.md) | Accepted |
| 0009 | [Keep files in S3-format storage, behind a setting](0009-file-storage.md) | Accepted |
| 0010 | [Count tutor replies in the tutor, not the AI gateway](0010-count-tutor-replies-in-the-tutor.md) | Accepted |
