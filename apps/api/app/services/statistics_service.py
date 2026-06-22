"""Workshop-scoped exam statistics and Excel workbook generation."""

import json
from io import BytesIO

import xlsxwriter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.exam import Exam
from app.models.identity import User
from app.models.operations import ExamParticipant, ExamResult, QuestionResult
from app.models.workforce import Position, Team


async def exam_statistics(db: AsyncSession, exam: Exam) -> dict:
    participants = (
        await db.execute(
            select(ExamParticipant, User, Team, Position)
            .join(User, User.id == ExamParticipant.user_id)
            .outerjoin(Team, Team.id == ExamParticipant.team_id)
            .outerjoin(Position, Position.id == ExamParticipant.position_id)
            .where(ExamParticipant.exam_id == exam.id, ExamParticipant.deleted_at.is_(None))
        )
    ).all()
    results = (
        await db.execute(
            select(ExamResult).where(ExamResult.exam_id == exam.id, ExamResult.deleted_at.is_(None))
        )
    ).scalars().all()
    best_result: dict[str, ExamResult] = {}
    for result in results:
        current = best_result.get(result.user_id)
        if current is None or result.total_score > current.total_score:
            best_result[result.user_id] = result

    def summarize(user_ids: list[str]) -> dict:
        scoped = [best_result[user_id] for user_id in user_ids if user_id in best_result]
        scores = [row.total_score for row in scoped]
        passed = sum(1 for row in scoped if row.is_passed)
        expected = len(user_ids)
        attended = len(scoped)
        bands = {"0-59": 0, "60-69": 0, "70-79": 0, "80-89": 0, "90-100": 0}
        for score in scores:
            if score < 60:
                bands["0-59"] += 1
            elif score < 70:
                bands["60-69"] += 1
            elif score < 80:
                bands["70-79"] += 1
            elif score < 90:
                bands["80-89"] += 1
            else:
                bands["90-100"] += 1
        return {
            "expected_count": expected,
            "attended_count": attended,
            "absent_count": expected - attended,
            "passed_count": passed,
            "failed_count": attended - passed,
            "pass_rate": round(passed / attended * 100, 2) if attended else 0,
            "average_score": round(sum(scores) / attended, 2) if attended else 0,
            "highest_score": max(scores) if scores else 0,
            "lowest_score": min(scores) if scores else 0,
            "score_bands": bands,
        }

    groups: dict[str, dict[str, list[str]]] = {"team": {}, "position": {}}
    people = []
    for participant, worker, team, position in participants:
        groups["team"].setdefault(team.name if team else "未分班组", []).append(worker.id)
        groups["position"].setdefault(position.name if position else "未设置岗位", []).append(worker.id)
        result = best_result.get(worker.id)
        people.append(
            {
                "user_id": worker.id,
                "employee_no": worker.employee_no,
                "name": worker.display_name,
                "team": team.name if team else "",
                "position": position.name if position else "",
                "status": participant.status,
                "score": result.total_score if result else None,
                "is_passed": result.is_passed if result else None,
                "accuracy": result.accuracy if result else None,
                "spent_seconds": result.spent_seconds if result else None,
                "submitted_at": result.submitted_at if result else None,
            }
        )
    question_rows = (
        await db.execute(
            select(QuestionResult).where(QuestionResult.exam_id == exam.id, QuestionResult.deleted_at.is_(None))
        )
    ).scalars().all()
    snapshot_items = {
        item["paper_question_id"]: item for item in json.loads(exam.exam_snapshot or "{}").get("items", [])
    }
    question_groups: dict[str, list[QuestionResult]] = {}
    for row in question_rows:
        question_groups.setdefault(row.paper_question_id, []).append(row)
    questions = []
    for paper_question_id, rows in question_groups.items():
        item = snapshot_items.get(paper_question_id, {})
        correct = sum(1 for row in rows if row.is_correct)
        questions.append(
            {
                "paper_question_id": paper_question_id,
                "question_id": rows[0].question_id,
                "question_type": rows[0].question_type,
                "stem": item.get("question", {}).get("stem", ""),
                "source_document_id": item.get("question", {}).get("source_document_id"),
                "answer_count": len(rows),
                "correct_count": correct,
                "correct_rate": round(correct / len(rows) * 100, 2) if rows else 0,
            }
        )
    questions.sort(key=lambda row: row["correct_rate"])
    return {
        "exam": {"id": exam.id, "name": exam.name, "workshop_id": exam.workshop_id},
        "summary": summarize([participant.user_id for participant, _, _, _ in participants]),
        "by_team": [dict(name=name, **summarize(ids)) for name, ids in groups["team"].items()],
        "by_position": [dict(name=name, **summarize(ids)) for name, ids in groups["position"].items()],
        "people": people,
        "questions": questions,
        "frequent_errors": questions[:10],
    }


def build_statistics_workbook(stats: dict) -> bytes:
    output = BytesIO()
    workbook = xlsxwriter.Workbook(
        output,
        {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False},
    )
    header = workbook.add_format({"bold": True, "bg_color": "#D9EAF7", "border": 1})
    percent = workbook.add_format({"num_format": "0.00%"})

    summary_sheet = workbook.add_worksheet("考试汇总")
    summary_sheet.set_column("A:A", 22)
    summary_sheet.set_column("B:B", 18)
    summary_sheet.write_row(0, 0, ["指标", "数值"], header)
    labels = [
        ("考试名称", stats["exam"]["name"]),
        ("应考人数", stats["summary"]["expected_count"]),
        ("实考人数", stats["summary"]["attended_count"]),
        ("缺考人数", stats["summary"]["absent_count"]),
        ("合格人数", stats["summary"]["passed_count"]),
        ("不合格人数", stats["summary"]["failed_count"]),
        ("合格率", stats["summary"]["pass_rate"] / 100),
        ("平均分", stats["summary"]["average_score"]),
        ("最高分", stats["summary"]["highest_score"]),
        ("最低分", stats["summary"]["lowest_score"]),
    ]
    for row, (label, value) in enumerate(labels, start=1):
        summary_sheet.write(row, 0, label)
        summary_sheet.write(row, 1, value, percent if label == "合格率" else None)
    team_start = len(labels) + 3
    summary_sheet.write_row(team_start, 0, ["班组", "应考", "实考", "缺考", "合格", "合格率", "平均分"], header)
    for offset, item in enumerate(stats["by_team"], start=1):
        summary_sheet.write_row(
            team_start + offset,
            0,
            [
                item["name"], item["expected_count"], item["attended_count"], item["absent_count"],
                item["passed_count"], item["pass_rate"] / 100, item["average_score"],
            ],
        )
        summary_sheet.write(team_start + offset, 5, item["pass_rate"] / 100, percent)

    detail = workbook.add_worksheet("人员成绩明细")
    detail.set_column("A:F", 16)
    detail.write_row(0, 0, ["工号", "姓名", "班组", "岗位", "状态", "分数", "是否合格", "正确率", "用时(秒)", "提交时间"], header)
    for row, item in enumerate(stats["people"], start=1):
        detail.write_row(
            row,
            0,
            [
                item["employee_no"] or "", item["name"], item["team"], item["position"], item["status"],
                item["score"] if item["score"] is not None else "", "是" if item["is_passed"] else "否" if item["is_passed"] is False else "",
                item["accuracy"] if item["accuracy"] is not None else "", item["spent_seconds"] or "",
                item["submitted_at"].strftime("%Y-%m-%d %H:%M:%S") if item["submitted_at"] else "",
            ],
        )

    analysis = workbook.add_worksheet("题目正确率分析")
    analysis.set_column("A:A", 8)
    analysis.set_column("B:B", 18)
    analysis.set_column("C:C", 60)
    analysis.write_row(0, 0, ["序号", "题型", "题干", "答题人数", "答对人数", "正确率", "来源资料ID"], header)
    for row, item in enumerate(stats["questions"], start=1):
        analysis.write_row(
            row,
            0,
            [
                row, item["question_type"], item["stem"], item["answer_count"], item["correct_count"],
                item["correct_rate"] / 100, item["source_document_id"] or "",
            ],
        )
        analysis.write(row, 5, item["correct_rate"] / 100, percent)
    workbook.close()
    return output.getvalue()
