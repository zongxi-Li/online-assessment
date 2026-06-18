"""AI 网关测试"""

from app.ai.gateway import gateway


def test_mock_generate_questions():
    """Mock 出题"""
    result = gateway.generate_questions(
        knowledge_points=["数据结构"],
        question_type="single_choice",
        count=3,
        difficulty="medium",
    )
    assert len(result) == 3
    for q in result:
        assert q["question_type"] == "single_choice"
        assert "stem" in q
        assert "answer" in q


def test_mock_grade_subjective():
    """Mock 主观题评分"""
    result = gateway.grade_subjective(
        question={"question_type": "short_answer", "stem": "测试", "answer": "参考答案"},
        student_answer="学生答案",
        max_score=10.0,
    )
    assert "score" in result
    assert 0 <= result["score"] <= 10.0
    assert "feedback" in result
    assert "confidence" in result


def test_mock_extract_knowledge():
    """Mock 知识点提取"""
    result = gateway.extract_knowledge_points("一些文本内容")
    assert isinstance(result, list)
    assert len(result) > 0
    for kp in result:
        assert "name" in kp


def test_mock_explain():
    """Mock 题目讲解"""
    result = gateway.explain_question(
        {
            "question_type": "single_choice",
            "stem": "测试题",
            "answer": {"selected_keys": ["A"]},
        }
    )
    assert isinstance(result, str)
    assert len(result) > 0


def test_mock_report_summary():
    """Mock 报告摘要"""
    result = gateway.generate_report_summary(
        {
            "avg_score": 85.5,
            "total_exams": 5,
            "weak_points": ["数据结构"],
        }
    )
    assert isinstance(result, str)
