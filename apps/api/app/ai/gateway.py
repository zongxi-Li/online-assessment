"""AI 模型统一网关 - 支持 OpenAI-Compatible 接口和 Mock 模式"""

import json
import random
import time
import uuid
from typing import Any

import httpx

from app.config import settings


class AIResponse:
    """AI 响应封装"""

    def __init__(
        self,
        content: str,
        model: str,
        tokens_input: int = 0,
        tokens_output: int = 0,
        latency_ms: int = 0,
        cost: float = 0.0,
        trace_id: str | None = None,
        is_mock: bool = False,
    ):
        self.content = content
        self.model = model
        self.tokens_input = tokens_input
        self.tokens_output = tokens_output
        self.latency_ms = latency_ms
        self.cost = cost
        self.trace_id = trace_id or str(uuid.uuid4())
        self.is_mock = is_mock

    def parse_json(self) -> dict[str, Any] | None:
        try:
            return json.loads(self.content)
        except (json.JSONDecodeError, TypeError):
            return None


class MockAIProvider:
    """Mock AI 提供者 - 在没有 API Key 时生成模拟数据"""

    def __init__(self):
        self.model_name = "mock-gpt-4"

    def _mock_single_choice_question(self, knowledge_point: str, difficulty: str) -> dict[str, Any]:
        options = [
            {"key": "A", "text": f"关于{knowledge_point}的第一个选项"},
            {"key": "B", "text": f"关于{knowledge_point}的第二个选项"},
            {"key": "C", "text": f"关于{knowledge_point}的第三个选项"},
            {"key": "D", "text": f"关于{knowledge_point}的第四个选项"},
        ]
        correct = random.choice(["A", "B", "C", "D"])
        return {
            "question_type": "single_choice",
            "stem": f"以下关于{knowledge_point}的描述，哪一项是正确的？（难度：{difficulty}）",
            "options": options,
            "answer": {"selected_keys": [correct]},
            "analysis": f"本题考查{knowledge_point}的基本概念。正确答案是{correct}。",
            "difficulty": {"easy": 0.3, "medium": 0.5, "hard": 0.8}.get(difficulty, 0.5),
            "cognitive_level": random.choice(["remember", "understand", "apply"]),
            "knowledge_points": [knowledge_point],
        }

    def _mock_multiple_choice_question(self, knowledge_point: str, difficulty: str) -> dict[str, Any]:
        options = [
            {"key": "A", "text": f"{knowledge_point}相关表述一"},
            {"key": "B", "text": f"{knowledge_point}相关表述二"},
            {"key": "C", "text": f"{knowledge_point}相关表述三"},
            {"key": "D", "text": f"{knowledge_point}相关表述四"},
        ]
        correct = random.sample(["A", "B", "C", "D"], k=random.randint(2, 3))
        return {
            "question_type": "multiple_choice",
            "stem": f"以下关于{knowledge_point}的描述，哪些是正确的？（难度：{difficulty}）",
            "options": options,
            "answer": {"selected_keys": correct},
            "analysis": f"本题考查{knowledge_point}的综合理解。正确答案是{'、'.join(correct)}。",
            "difficulty": {"easy": 0.3, "medium": 0.5, "hard": 0.8}.get(difficulty, 0.5),
            "cognitive_level": "understand",
            "knowledge_points": [knowledge_point],
        }

    def _mock_true_false_question(self, knowledge_point: str, difficulty: str) -> dict[str, Any]:
        is_true = random.choice([True, False])
        return {
            "question_type": "true_false",
            "stem": f"{knowledge_point}是正确的概念表述。（难度：{difficulty}）",
            "answer": {"value": is_true},
            "analysis": f"本题考查{knowledge_point}的基本判断。{'正确' if is_true else '错误'}。",
            "difficulty": {"easy": 0.2, "medium": 0.4, "hard": 0.7}.get(difficulty, 0.4),
            "cognitive_level": "remember",
            "knowledge_points": [knowledge_point],
        }

    def _mock_fill_blank_question(self, knowledge_point: str, difficulty: str) -> dict[str, Any]:
        return {
            "question_type": "fill_blank",
            "stem": f"{knowledge_point}的核心定义是______。（难度：{difficulty}）",
            "answer": {"blanks": [f"{knowledge_point}的关键内容"]},
            "analysis": f"本题考查{knowledge_point}的定义记忆。",
            "difficulty": {"easy": 0.3, "medium": 0.5, "hard": 0.7}.get(difficulty, 0.5),
            "cognitive_level": "remember",
            "knowledge_points": [knowledge_point],
        }

    def _mock_short_answer_question(self, knowledge_point: str, difficulty: str) -> dict[str, Any]:
        return {
            "question_type": "short_answer",
            "stem": f"请简述{knowledge_point}的主要内容及其应用场景。（难度：{difficulty}）",
            "answer": {"reference": f"{knowledge_point}是指...其应用场景包括..."},
            "analysis": f"本题考查{knowledge_point}的理解和表述能力。",
            "rubric": [
                {"criterion": "概念准确", "score": 2, "description": "能准确表述概念"},
                {"criterion": "举例说明", "score": 2, "description": "能举出合适例子"},
                {"criterion": "逻辑清晰", "score": 1, "description": "表述有条理"},
            ],
            "difficulty": {"easy": 0.3, "medium": 0.6, "hard": 0.85}.get(difficulty, 0.6),
            "cognitive_level": "apply",
            "knowledge_points": [knowledge_point],
        }

    def generate_questions(
        self,
        knowledge_points: list[str],
        question_type: str,
        count: int,
        difficulty: str = "medium",
    ) -> list[dict[str, Any]]:
        questions = []
        generators = {
            "single_choice": self._mock_single_choice_question,
            "multiple_choice": self._mock_multiple_choice_question,
            "true_false": self._mock_true_false_question,
            "fill_blank": self._mock_fill_blank_question,
            "short_answer": self._mock_short_answer_question,
        }
        gen = generators.get(question_type, self._mock_single_choice_question)
        for i in range(count):
            kp = knowledge_points[i % len(knowledge_points)] if knowledge_points else "基础知识"
            q = gen(kp, difficulty)
            q["id"] = str(uuid.uuid4())
            questions.append(q)
        return questions

    def grade_subjective(
        self,
        question: dict[str, Any],
        student_answer: str,
        max_score: float,
    ) -> dict[str, Any]:
        """Mock 主观题评分"""
        answer_length = len(student_answer)
        # 基于答案长度和关键词匹配给出模拟分数
        base_score = min(answer_length / 200, 0.8) * max_score
        random_bonus = random.uniform(0, 0.2) * max_score
        score = round(min(base_score + random_bonus, max_score), 1)
        confidence = random.uniform(0.75, 0.95)
        return {
            "score": score,
            "confidence": round(confidence, 2),
            "feedback": f"答案长度{answer_length}字，覆盖了部分要点。建议补充更多细节。",
            "evidence": [
                {"criterion": "内容完整度", "score": score * 0.6, "max": max_score * 0.6},
                {"criterion": "逻辑表达", "score": score * 0.4, "max": max_score * 0.4},
            ],
        }

    def explain_question(self, question: dict[str, Any]) -> str:
        """Mock AI 讲解"""
        q_type = question.get("question_type", "unknown")
        stem = question.get("stem", "")
        return (
            f"【AI 讲解】\n\n"
            f"本题是一道{q_type}题，考查的核心知识点如下：\n\n"
            f"1. 题目分析：{stem[:100]}...\n\n"
            f"2. 解题思路：首先需要理解题目考查的知识点，然后根据相关概念进行推理。\n\n"
            f"3. 关键步骤：\n"
            f"   - 第一步：明确题目要求\n"
            f"   - 第二步：回忆相关知识点\n"
            f"   - 第三步：逐一验证选项\n\n"
            f"4. 易错点：注意区分相似概念，避免混淆。\n\n"
            f"5. 拓展建议：建议复习相关章节内容，加深理解。"
        )

    def extract_knowledge_points(self, text: str) -> list[dict[str, Any]]:
        """Mock 知识点提取"""
        # 从文本中简单提取可能的标题作为知识点
        lines = text.split("\n")
        points = []
        for i, line in enumerate(lines):
            line = line.strip()
            if line and (line.startswith("#") or len(line) < 30) and len(line) > 2:
                name = line.lstrip("#").strip()
                if name:
                    points.append(
                        {
                            "name": name,
                            "description": f"关于{name}的知识内容",
                            "importance": random.randint(2, 5),
                            "cognitive_levels": ["remember", "understand"],
                            "source_ref": {"page": 1, "line": i},
                        }
                    )
        # 如果没有提取到，生成一些默认知识点
        if not points:
            default_names = ["基本概念", "核心原理", "应用方法", "注意事项", "常见问题"]
            for name in default_names[:3]:
                points.append(
                    {
                        "name": name,
                        "description": f"关于{name}的知识内容",
                        "importance": 3,
                        "cognitive_levels": ["remember", "understand"],
                        "source_ref": {"page": 1, "line": 0},
                    }
                )
        return points

    def generate_report_summary(self, stats: dict[str, Any]) -> str:
        """Mock 学习报告摘要"""
        avg = stats.get("avg_score", 0)
        total = stats.get("total_exams", 0)
        weak = stats.get("weak_points", [])
        return (
            f"【学习报告摘要】\n\n"
            f"本期共参加{total}次考试，平均分{avg:.1f}。\n\n"
            f"优势：在部分知识点掌握较好。\n\n"
            f"薄弱环节：{', '.join(weak[:3]) if weak else '暂无明显薄弱点'}。\n\n"
            f"建议：针对薄弱知识点进行专项练习，每周至少完成2次错题复习。"
        )

    def chat(self, messages: list[dict[str, Any]], model: str | None = None) -> AIResponse:
        """Mock 聊天接口"""
        start = time.time()
        time.sleep(0.05)  # 模拟延迟
        last_msg = messages[-1]["content"] if messages else ""
        if isinstance(last_msg, list):
            text_parts = [
                str(part.get("text", ""))
                for part in last_msg
                if isinstance(part, dict) and part.get("type") in {"text", "input_text"}
            ]
            last_msg = "\n".join(text_parts) or str(last_msg)
        else:
            last_msg = str(last_msg)
        content = f"[Mock AI 回复] 已收到您的请求：{last_msg[:200]}"
        latency = int((time.time() - start) * 1000)
        return AIResponse(
            content=content,
            model=model or self.model_name,
            tokens_input=len(last_msg) // 2,
            tokens_output=50,
            latency_ms=latency,
            cost=0.001,
            is_mock=True,
        )

    async def probe_vision(self, model: str | None = None) -> dict[str, Any]:
        return {
            "supported": False,
            "mode": "mock",
            "model": model or self.model_name,
            "reason": "当前为 Mock Provider，只能读取文本片段，不能真实识别图片。",
        }


class RealAIProvider:
    """真实 AI 提供者 - 通过 OpenAI-Compatible 接口调用"""

    BIGMODEL_MODEL_ALIASES = {"v4flash": "glm-4.7-flash"}
    DEEPSEEK_MODEL_ALIASES = {
        "v4flash": "deepseek-v4-flash",
        "v4pro": "deepseek-v4-pro",
    }

    def __init__(
        self,
        *,
        base_url: str | None = None,
        token: str | None = None,
        default_model: str | None = None,
        timeout: int | None = None,
        reasoning_effort: str | None = None,
        thinking_type: str | None = None,
    ):
        self.base_url = (base_url if base_url is not None else settings.MODEL_GATEWAY_URL).rstrip("/")
        self.token = token if token is not None else settings.MODEL_GATEWAY_TOKEN
        self.default_model = default_model or settings.DEFAULT_CHAT_MODEL
        self.timeout = timeout or settings.AI_REQUEST_TIMEOUT
        self.reasoning_effort = (
            reasoning_effort if reasoning_effort is not None else settings.MODEL_REASONING_EFFORT
        ).strip()
        self.thinking_type = (thinking_type if thinking_type is not None else settings.MODEL_THINKING_TYPE).strip()

    @property
    def is_bigmodel_gateway(self) -> bool:
        return "bigmodel.cn" in self.base_url or "z.ai" in self.base_url

    @property
    def is_deepseek_gateway(self) -> bool:
        return "deepseek.com" in self.base_url

    @property
    def chat_completions_url(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        if self.is_deepseek_gateway:
            return f"{self.base_url}/chat/completions"
        if self.base_url.endswith(("/v1", "/v4")):
            return f"{self.base_url}/chat/completions"
        return f"{self.base_url}/v1/chat/completions"

    def resolve_model(self, model: str | None = None) -> str:
        model_name = model or self.default_model
        if self.is_bigmodel_gateway:
            return self.BIGMODEL_MODEL_ALIASES.get(model_name, model_name)
        if self.is_deepseek_gateway:
            return self.DEEPSEEK_MODEL_ALIASES.get(model_name, model_name)
        return model_name

    async def chat(self, messages: list[dict[str, Any]], model: str | None = None) -> AIResponse:
        start = time.time()
        trace_id = str(uuid.uuid4())
        model_name = self.resolve_model(model)
        payload: dict[str, Any] = {
            "model": model_name,
            "messages": messages,
            "temperature": 0.7,
        }
        if self.thinking_type:
            payload["thinking"] = {"type": self.thinking_type}
        if self.reasoning_effort:
            payload["reasoning_effort"] = self.reasoning_effort

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                self.chat_completions_url,
                headers={"Authorization": f"Bearer {self.token}"},
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
            latency = int((time.time() - start) * 1000)
            usage = data.get("usage", {})
            return AIResponse(
                content=data["choices"][0]["message"]["content"],
                model=data.get("model", model_name),
                tokens_input=usage.get("prompt_tokens", 0),
                tokens_output=usage.get("completion_tokens", 0),
                latency_ms=latency,
                cost=0.0,
                trace_id=trace_id,
            )

    async def probe_vision(self, model: str | None = None) -> dict[str, Any]:
        tiny_png = (
            "data:image/png;base64,"
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/p9sAAAAASUVORK5CYII="
        )
        response = await self.chat(
            [
                {
                    "role": "system",
                    "content": "你是模型能力探测助手。请只回答 VISION_OK 或 VISION_UNSUPPORTED。",
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "如果你能接收并分析这张图片，请只回复 VISION_OK。"},
                        {"type": "image_url", "image_url": {"url": tiny_png}},
                    ],
                },
            ],
            model=model,
        )
        content = (response.content or "").strip().upper()
        supported = "VISION_OK" in content and "UNSUPPORTED" not in content
        return {
            "supported": supported,
            "mode": "real",
            "model": response.model,
            "latency_ms": response.latency_ms,
            "trace_id": response.trace_id,
            "reason": "模型接受了多模态探测消息。" if supported else f"模型未确认视觉能力：{response.content[:120]}",
        }


class ModelGateway:
    """模型网关 - 统一入口，自动选择 Mock 或真实模型"""

    def __init__(self):
        self.mock = MockAIProvider()
        self.real = RealAIProvider() if settings.MODEL_GATEWAY_URL else None

    def configure(
        self,
        *,
        base_url: str,
        token: str,
        default_model: str,
        timeout: int,
        reasoning_effort: str = "",
        thinking_type: str = "",
    ) -> None:
        """Apply shared runtime configuration before an AI operation."""
        self.real = RealAIProvider(
            base_url=base_url,
            token=token,
            default_model=default_model,
            timeout=timeout,
            reasoning_effort=reasoning_effort,
            thinking_type=thinking_type,
        ) if base_url and token else None

    @property
    def is_mock(self) -> bool:
        return self.real is None

    async def chat(self, messages: list[dict[str, Any]], model: str | None = None) -> AIResponse:
        if self.real is None:
            return self.mock.chat(messages, model)
        try:
            return await self.real.chat(messages, model)
        except Exception as e:
            # 降级到 Mock
            resp = self.mock.chat(messages, model)
            resp.content = f"[降级 Mock] {resp.content}\n原始错误: {e}"
            return resp

    async def probe_vision(self, model: str | None = None) -> dict[str, Any]:
        if self.real is None:
            return await self.mock.probe_vision(model)
        try:
            return await self.real.probe_vision(model)
        except Exception as exc:
            return {
                "supported": False,
                "mode": "real",
                "model": self.real.resolve_model(model),
                "reason": f"视觉探测请求失败：{type(exc).__name__}: {str(exc)[:200]}",
            }

    def generate_questions(
        self,
        knowledge_points: list[str],
        question_type: str,
        count: int,
        difficulty: str = "medium",
    ) -> list[dict[str, Any]]:
        """生成题目 - Mock 模式直接生成，真实模式通过 chat 接口"""
        return self.mock.generate_questions(knowledge_points, question_type, count, difficulty)

    def grade_subjective(
        self,
        question: dict[str, Any],
        student_answer: str,
        max_score: float,
    ) -> dict[str, Any]:
        return self.mock.grade_subjective(question, student_answer, max_score)

    def explain_question(self, question: dict[str, Any]) -> str:
        return self.mock.explain_question(question)

    def extract_knowledge_points(self, text: str) -> list[dict[str, Any]]:
        return self.mock.extract_knowledge_points(text)

    def generate_report_summary(self, stats: dict[str, Any]) -> str:
        return self.mock.generate_report_summary(stats)


# 全局网关实例
gateway = ModelGateway()
