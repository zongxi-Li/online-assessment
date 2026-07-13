# Database Model Consistency Baseline

Alembic head is the source of truth for physical database structure. SQLAlchemy ORM metadata and production API/service code must not declare or access tables that Alembic head has removed.

## Fourth-Batch Matrix

| Object | Alembic head | ORM metadata | Production access | Final handling |
| --- | --- | --- | --- | --- |
| `wrong_questions` | Dropped by `0012`, repeated by `0013/0014`; absent at head | Removed from registered metadata | Legacy learning routes return 410 | Deleted old model/service access |
| `favorite_questions` | Dropped by `0012`, repeated by `0013/0014`; absent at head | Removed from registered metadata | Legacy learning routes return 410 | Deleted old model/service access |
| `learning_events` | Dropped by `0012`, repeated by `0013/0014`; absent at head | Removed from registered metadata | Legacy practice routes return 410 | Deleted old model/service access |
| `knowledge_mastery` | Dropped by `0012`, repeated by `0013/0014`; absent at head | Removed from registered metadata | No production route | Deleted old model |
| `learning_reports` | Dropped by `0012`, repeated by `0013/0014`; absent at head | Removed from registered metadata | Legacy report routes return 410 | Deleted old model/service access |
| `recommendations` | Dropped by `0012`, repeated by `0013/0014`; absent at head | Removed from registered metadata | Legacy recommendation routes return 410 | Deleted old model/service access |
| `grading_tasks` | Dropped by `0012`, repeated by `0013/0014`; absent at head | Removed from registered metadata | Legacy grading routes return 410 | Deleted old model/service access |
| `submissions` | Dropped by `0012`, repeated by `0013/0014`; absent at head | Removed from registered metadata | Legacy submission routes return 410 | Deleted old model/service access |
| `appeals` | Dropped by `0012`, repeated by `0013/0014`; absent at head | Removed from registered metadata | Legacy appeal route returns 410 | Deleted old model/service access |
| `paper_blueprints` | Dropped by `0012`, repeated by `0013/0014`; absent at head | Removed from registered metadata | Legacy paper routes return 410 | Deleted old model and route access |
| `paper_items` | Dropped by `0012`, repeated by `0013/0014`; absent at head | Removed from registered metadata | Legacy paper/exam routes return 410 | Deleted old model and route access |

## Formal Grading Chain

Current production grading uses:

- `exams`
- `exam_attempts`
- `exam_answers`
- immutable `exam_snapshot`
- `exam_results`
- `question_results`

The active worker endpoints are under `/api/worker/exams` and `/api/worker/attempts`. They call `grade_snapshot_attempt()`, which reads the exam snapshot and writes `exam_results` / `question_results`. It does not create `grading_tasks`, `submissions`, `appeals`, wrong-question rows, learning events, or recommendations.

## Guardrails

- `tests/test_database_model_consistency.py` asserts removed legacy tables are not present in SQLAlchemy metadata.
- Legacy learning, grading, exam, and paper API tests assert authorized callers receive stable HTTP 410 tombstones.
- OpenAPI generation must not require removed ORM models or old schema classes.
- `Base.metadata.create_all()` in tests must not be used as proof that removed production tables exist.

## Retained For Later Batches

This batch intentionally does not perform physical cleanup migrations and does not rewrite historical Alembic files. The following compatibility areas remain for a later, separately scoped migration audit:

- `Document`, `DocumentVersion`, `DocumentChunk`, `KnowledgePoint`, `Chapter`, and `Course` compatibility.
- `document_knowledge_points`, `question_document_ai_sources`, image asset compatibility tables, and Mock Provider consolidation.
- Legacy `classes`, `organizations`, `style_profiles`, and `style_profile_versions` drift where removal would require broader identity/content/style migration design.
