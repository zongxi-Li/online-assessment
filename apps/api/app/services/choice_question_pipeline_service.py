"""Unified pipeline facade for text and image AB choice candidates."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.identity import User
from app.models.question import GeneratedQuestionCandidate, QuestionGenerationTask
from app.services.candidate_generation_service import QuestionCandidateGenerationService
from app.services.candidate_review_publish_service import compute_candidate_content_hash
from app.services.choice_candidate_validator import (
    ChoiceCandidateValidator,
    answer_keys,
    json_loads,
    normalize_choice_question_type,
    normalize_options,
)
from app.services.image_candidate_service import ImageQuestionCandidateService


@dataclass(frozen=True)
class ChoiceQuestionBlueprint:
    question_mode: str
    question_type: str
    option_count: int = 2
    answer_count: int = 1
    target_answer_key: str = "A"
    knowledge_atom_id: str | None = None
    media_asset_id: str | None = None
    difficulty: str = "MEDIUM"
    option_style: str = "SHORT_LABEL"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ChoiceAnswerBalancer:
    def balanced_sequence(self, count: int, *, start_with: str = "A") -> list[str]:
        if count <= 0:
            return []
        start = "B" if str(start_with).upper() == "B" else "A"
        other = "A" if start == "B" else "B"
        remaining = {"A": count // 2, "B": count // 2}
        if count % 2:
            remaining[start] += 1
        sequence: list[str] = []
        while len(sequence) < count:
            preferred = start if remaining[start] >= remaining[other] else other
            if self._would_break_streak(sequence, preferred):
                preferred = other
            if remaining[preferred] <= 0:
                preferred = other
            if remaining[preferred] <= 0:
                break
            sequence.append(preferred)
            remaining[preferred] -= 1
        result = ChoiceCandidateValidator().validate_answer_distribution(
            [{"answer": {"selected_keys": [key]}, "options": [{"key": "A", "text": "A"}, {"key": "B", "text": "B"}]} for key in sequence]
        )
        if not result.passed:
            raise HTTPException(status_code=500, detail="无法生成满足连续性要求的答案分布")
        return sequence

    def _would_break_streak(self, sequence: list[str], key: str) -> bool:
        return len(sequence) >= 3 and sequence[-3:] == [key, key, key]


class ChoiceQuestionPipelineService:
    def __init__(self) -> None:
        self.validator = ChoiceCandidateValidator()
        self.answer_balancer = ChoiceAnswerBalancer()

    def build_text_blueprints(
        self,
        *,
        knowledge_atom_ids: list[str],
        difficulty: str = "MEDIUM",
        start_answer_key: str = "A",
    ) -> list[ChoiceQuestionBlueprint]:
        answers = self.answer_balancer.balanced_sequence(len(knowledge_atom_ids), start_with=start_answer_key)
        return [
            ChoiceQuestionBlueprint(
                question_mode="TEXT_ONLY",
                question_type="single_choice",
                target_answer_key=answers[index],
                knowledge_atom_id=knowledge_atom_id,
                difficulty=difficulty.upper(),
                option_style="SHORT_LABEL",
            )
            for index, knowledge_atom_id in enumerate(knowledge_atom_ids)
        ]

    def build_image_blueprints(
        self,
        *,
        media_asset_id: str,
        count: int,
        difficulty: str = "MEDIUM",
        start_answer_key: str = "A",
    ) -> list[ChoiceQuestionBlueprint]:
        answers = self.answer_balancer.balanced_sequence(count, start_with=start_answer_key)
        return [
            ChoiceQuestionBlueprint(
                question_mode="IMAGE_BASED",
                question_type="image_single_choice",
                target_answer_key=answers[index],
                media_asset_id=media_asset_id,
                difficulty=difficulty.upper(),
                option_style="VISUAL_SHORT_LABEL",
            )
            for index in range(count)
        ]

    async def generate_text_choice_candidates(
        self,
        db: AsyncSession,
        task: QuestionGenerationTask,
        user_id: str,
        *,
        knowledge_point_ids: list[str] | None = None,
    ) -> list[GeneratedQuestionCandidate]:
        created = await QuestionCandidateGenerationService().generate_for_task(
            db,
            task,
            user_id,
            knowledge_point_ids=knowledge_point_ids,
            option_count=2,
        )
        blueprints = self.build_text_blueprints(
            knowledge_atom_ids=[
                self._first_or_blank(json_loads(candidate.knowledge_point_ids, []))
                for candidate in created
                if normalize_choice_question_type(candidate.question_type) == "single_choice"
            ],
            difficulty=self._difficulty_from_task(task),
        )
        single_choice_candidates = [
            candidate for candidate in created if normalize_choice_question_type(candidate.question_type) == "single_choice"
        ]
        for candidate, blueprint in zip(single_choice_candidates, blueprints, strict=False):
            self._apply_target_answer_key(candidate, blueprint.target_answer_key)
            candidate.question_type = "single_choice"
            self._append_blueprint_metadata(candidate, blueprint)
        self._validate_batch(created)
        return created

    async def generate_image_choice_candidates(
        self,
        db: AsyncSession,
        *,
        user: User,
        media_asset_id: str,
        media_region_id: str | None,
        source_document_id: str | None,
        standard_text: str,
        visual_summary: str | None,
        count: int,
        difficulty: str,
        workshop_id: str | None = None,
        option_count: int = 2,
    ) -> list[GeneratedQuestionCandidate]:
        if option_count != 2:
            raise HTTPException(status_code=422, detail="图片选择题当前只支持 A/B 二选一")
        blueprints = self.build_image_blueprints(media_asset_id=media_asset_id, count=count, difficulty=difficulty)
        created = await ImageQuestionCandidateService().generate_candidates(
            db,
            user=user,
            media_asset_id=media_asset_id,
            media_region_id=media_region_id,
            source_document_id=source_document_id,
            standard_text=standard_text,
            visual_summary=visual_summary,
            count=count,
            difficulty=difficulty,
            workshop_id=workshop_id,
            option_count=2,
            target_answer_keys=[blueprint.target_answer_key for blueprint in blueprints],
        )
        for candidate, blueprint in zip(created, blueprints, strict=False):
            candidate.question_type = "image_single_choice"
            self._append_blueprint_metadata(candidate, blueprint)
        self._validate_batch(created)
        return created

    def _apply_target_answer_key(self, candidate: GeneratedQuestionCandidate, target_key: str) -> None:
        target = "B" if str(target_key).upper() == "B" else "A"
        options = normalize_options(json_loads(candidate.options, []))
        current_keys = answer_keys({"correct_answers": json_loads(candidate.correct_answers, [])})
        current = current_keys[0] if current_keys else next((option["key"] for option in options if option.get("correct")), "A")
        if current == target:
            self._sync_correct_flags(candidate, options, target)
            return
        swapped = []
        for option in options:
            new_key = target if option["key"] == current else current if option["key"] == target else option["key"]
            swapped.append({**option, "key": new_key})
        swapped.sort(key=lambda item: item["key"])
        self._sync_correct_flags(candidate, swapped, target)

    def _sync_correct_flags(self, candidate: GeneratedQuestionCandidate, options: list[dict[str, Any]], answer_key: str) -> None:
        normalized = []
        for option in options:
            text = option.get("text") or option.get("content") or ""
            normalized.append({**option, "text": text, "content": text, "correct": option["key"] == answer_key})
        candidate.options = json.dumps(normalized, ensure_ascii=False)
        candidate.correct_answers = json.dumps([answer_key], ensure_ascii=False)
        candidate.content_hash = None
        if candidate.validation_status == "PASSED":
            candidate.validated_content_hash = None

    def _append_blueprint_metadata(self, candidate: GeneratedQuestionCandidate, blueprint: ChoiceQuestionBlueprint) -> None:
        metadata = json_loads(candidate.model_metadata, {})
        metadata["choiceBlueprint"] = blueprint.to_dict()
        candidate.model_metadata = json.dumps(metadata, ensure_ascii=False, default=str)

    def _validate_batch(self, candidates: list[GeneratedQuestionCandidate]) -> None:
        payloads = []
        for candidate in candidates:
            payload = {
                "question_type": normalize_choice_question_type(candidate.question_type),
                "stem": candidate.stem,
                "options": json_loads(candidate.options, []),
                "correct_answers": json_loads(candidate.correct_answers, []),
                "source_evidence": json_loads(candidate.source_evidence, []),
            }
            if payload["question_type"] not in {"single_choice", "image_single_choice"}:
                continue
            first_evidence = payload["source_evidence"][0] if payload["source_evidence"] else {}
            if isinstance(first_evidence, dict):
                payload["visual_evidence"] = first_evidence.get("visualEvidence") or first_evidence.get("visual_evidence") or ""
                payload["standard_evidence"] = first_evidence.get("standardEvidence") or first_evidence.get("standard_evidence") or first_evidence.get("sourceText") or ""
            payloads.append(payload)
            result = self.validator.validate_candidate(payload, has_media_link=payload["question_type"] == "image_single_choice")
            if not result.passed:
                candidate.status = "FAILED"
                candidate.validation_status = "FAILED"
                existing = json_loads(candidate.validation_result, {})
                existing["choiceValidation"] = result.to_dict()
                candidate.validation_result = json.dumps(existing, ensure_ascii=False)
            else:
                candidate.content_hash = compute_candidate_content_hash(candidate)
                candidate.validated_content_hash = candidate.content_hash
        distribution = self.validator.validate_answer_distribution(payloads)
        if not distribution.passed:
            for candidate in candidates:
                candidate.status = "FAILED"
                candidate.validation_status = "FAILED"
                existing = json_loads(candidate.validation_result, {})
                existing["choiceAnswerDistribution"] = distribution.to_dict()
                candidate.validation_result = json.dumps(existing, ensure_ascii=False)

    def _first_or_blank(self, values: list[Any]) -> str | None:
        return str(values[0]) if values else None

    def _difficulty_from_task(self, task: QuestionGenerationTask) -> str:
        avg = ((task.difficulty_min or 0.5) + (task.difficulty_max or 0.5)) / 2
        if avg < 0.4:
            return "EASY"
        if avg >= 0.7:
            return "HARD"
        return "MEDIUM"
