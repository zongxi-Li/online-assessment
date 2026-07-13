# WeChat Question System Frozen Business Chain V1

This document records the frozen production chain after the second removal batch.
Code facts take precedence over older design notes.

## Formal Question Generation Chain

```text
SourceDocument
-> PDF Visual Parse V2
-> Visual Block
-> Knowledge Block
-> cleaning and manual confirmation
-> generated_question_candidates
-> automatic validation
-> manual review
-> CandidatePublishService
-> questions / question_versions
-> published Question
-> PaperQuestion
-> published paper
-> exam snapshot
-> answer and grading
```

Rules:

- Document-based AI question generation must go through Visual Parse V2, Knowledge Blocks, candidates, validation, manual review, and publish.
- New questions added to `paper_questions` must have `Question.status == "published"`.
- Published papers and exams continue to rely on snapshots. This stage does not rewrite historical `paper_questions`.
- The only formal AI write path is `CandidatePublishService`.

## Prohibited Bypasses

- Legacy document direct generation of formal questions and papers.
- Direct regeneration of formal questions from `DocumentChunk`.
- Adding unpublished questions to papers.
- Publishing candidates without manual review.
- Reintroducing binary two-option generation.
- Re-registering legacy image candidate APIs.

## Tombstone URLs

These legacy URLs remain registered only for compatibility and must return HTTP 410:

- `POST /api/ai/questions/generate-from-documents`
  - code: `LEGACY_DOCUMENT_GENERATION_DISABLED`
  - implementation status: tombstone only
  - service status: `generate_document_paper` removed

- `POST /api/paper-versions/{version_id}/questions/{paper_question_id}/regenerate`
  - code: `LEGACY_PAPER_REGENERATION_DISABLED`
  - implementation status: tombstone only
  - service status: legacy regenerate service removed

- `POST /api/paper-versions/{version_id}/question-types/{question_type}/regenerate`
  - code: `LEGACY_PAPER_REGENERATION_DISABLED`
  - implementation status: tombstone only
  - service status: legacy regenerate service removed

- `POST /api/paper-versions/{version_id}/regenerate`
  - code: `LEGACY_PAPER_REGENERATION_DISABLED`
  - implementation status: tombstone only
  - service status: legacy regenerate service removed

The tombstone routes still enforce existing authentication and role dependencies. Authorized old callers receive 410. Unauthorized callers continue to follow the existing auth behavior.

## Formal Question Write Points

- Manual formal question creation:
  - API: `/api/questions`
  - allowed action: creates formal question drafts through the normal question management workflow.
  - paper rule: the question must be published before it can be added to a paper.

- `CandidatePublishService`:
  - allowed action: publishes reviewed candidates into `questions` and `question_versions`.
  - AI rule: this is the only AI path allowed to create formal questions.

- Question editing and version management:
  - API: existing question edit/review/publish endpoints.
  - allowed action: edits existing formal questions and creates versions according to review rules.
  - paper rule: existing exam snapshots are not rewritten by current question edits.

## Identity Freeze Rules

- Worker profile creation pre-creates a `User`.
- Initial user status is `PENDING_ACTIVATION`.
- Worker account identity satisfies `username == employee_no`.
- `WorkerProfile.user_id` is assigned when the profile is created.
- Invitation registration activates the existing `User` and `WorkerProfile`.
- Invitation registration must not create a second `User`.

## Retained Shared Objects

- `Document`, `DocumentVersion`, and `DocumentChunk` remain because training document upload, existing document views, V2 compatibility, and tests still use them.
- Shared model provider infrastructure remains because candidate generation, review, visual parsing, and other active AI capabilities still use it.
- Snapshot helpers remain because paper creation, paper export, exam dispatch, and historical reads depend on paper question snapshots.

## Not Handled In This Stage

- Database old table and field deletion.
- Historical Alembic cleanup.
- learning/grading ORM drift.
- UNKNOWN Celery Tasks.
- Redis historical messages.
- Docker Worker consolidation.
- Mock Provider consolidation.
- `Document` / `DocumentChunk` data migration.
