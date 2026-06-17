"""初始化演示数据 - 创建默认租户、管理员、角色、课程和示例题目"""

import asyncio
import json

from app.core.security import hash_password
from app.database import Base, async_session_factory, engine
from app.models.content import Course, KnowledgePoint
from app.models.identity import Class, Organization, Role, Tenant, User
from app.models.paper import Paper, PaperBlueprint, PaperItem
from app.models.question import Question, QuestionVersion


async def seed():
    print("开始初始化演示数据...")

    # 创建表（开发模式）
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    print("数据库表已创建")

    async with async_session_factory() as db:
        # 1. 创建默认租户
        tenant = Tenant(
            id="default-tenant",
            name="演示机构",
            code="demo",
            status="active",
            max_users=10000,
        )
        db.add(tenant)
        await db.flush()

        # 2. 创建组织
        org = Organization(
            tenant_id="default-tenant",
            name="总部",
            code="HQ",
            path="/HQ",
            org_type="school",
        )
        db.add(org)
        await db.flush()

        # 3. 创建角色
        roles = [
            Role(tenant_id="default-tenant", name="机构管理员", code="admin",
                 permissions=json.dumps(["*"]), is_system=True),
            Role(tenant_id="default-tenant", name="教师", code="teacher",
                 permissions=json.dumps(["exam.create", "exam.publish", "class.read", "class.manage",
                                        "question.read", "report.class", "content.read"])),
            Role(tenant_id="default-tenant", name="命题人", code="question_writer",
                 permissions=json.dumps(["content.create", "content.parse", "question.generate",
                                        "question.create", "question.edit", "paper.create"])),
            Role(tenant_id="default-tenant", name="审核人", code="reviewer",
                 permissions=json.dumps(["question.review", "question.publish", "style.evaluate",
                                        "paper.review", "grading.review"])),
            Role(tenant_id="default-tenant", name="学生", code="student",
                 permissions=json.dumps(["exam.participate", "learning.read", "learning.update"])),
        ]
        for r in roles:
            db.add(r)
        await db.flush()

        # 4. 创建管理员
        from app.config import settings
        admin = User(
            tenant_id="default-tenant",
            username=settings.ADMIN_USERNAME,
            display_name="系统管理员",
            email=settings.ADMIN_EMAIL,
            hashed_password=hash_password(settings.ADMIN_PASSWORD),
            user_type="admin",
            role_code="admin",
            organization_id=org.id,
            is_super_admin=True,
            permissions=json.dumps(["*"]),
        )
        db.add(admin)

        # 5. 创建教师
        teacher = User(
            tenant_id="default-tenant",
            username="teacher",
            display_name="张老师",
            hashed_password=hash_password("teacher123"),
            user_type="teacher",
            role_code="teacher",
            organization_id=org.id,
            permissions=json.dumps(["exam.create", "exam.publish", "class.read", "class.manage",
                                   "question.read", "report.class", "content.read"]),
        )
        db.add(teacher)

        # 6. 创建学生
        student = User(
            tenant_id="default-tenant",
            username="student",
            display_name="李同学",
            hashed_password=hash_password("student123"),
            user_type="student",
            role_code="student",
            organization_id=org.id,
            permissions=json.dumps(["exam.participate", "learning.read", "learning.update"]),
        )
        db.add(student)
        await db.flush()

        # 7. 创建班级
        cls = Class(
            tenant_id="default-tenant",
            organization_id=org.id,
            name="2026级一班",
            code="2026-1",
            course_name="计算机基础",
            teacher_id=teacher.id,
            student_count=1,
        )
        db.add(cls)
        await db.flush()

        # 8. 创建课程
        course = Course(
            tenant_id="default-tenant",
            name="计算机基础",
            code="CS101",
            description="计算机基础知识课程",
        )
        db.add(course)
        await db.flush()

        # 9. 创建知识点
        kps = [
            {"name": "计算机组成原理", "importance": 5},
            {"name": "操作系统基础", "importance": 5},
            {"name": "数据结构", "importance": 4},
            {"name": "网络基础", "importance": 4},
            {"name": "数据库概念", "importance": 3},
        ]
        kp_ids = []
        for kp_data in kps:
            kp = KnowledgePoint(
                tenant_id="default-tenant",
                course_id=course.id,
                name=kp_data["name"],
                importance=kp_data["importance"],
                cognitive_levels=json.dumps(["remember", "understand", "apply"]),
                status="confirmed",
            )
            db.add(kp)
            await db.flush()
            kp_ids.append(kp.id)

        # 10. 创建示例题目
        sample_questions = [
            {
                "question_type": "single_choice",
                "stem": "计算机的中央处理器是以下哪个部件？",
                "answer": json.dumps({"selected_keys": ["A"]}),
                "options": json.dumps([
                    {"key": "A", "text": "CPU"},
                    {"key": "B", "text": "内存"},
                    {"key": "C", "text": "硬盘"},
                    {"key": "D", "text": "显卡"},
                ]),
                "analysis": "CPU（中央处理器）是计算机的核心部件，负责执行指令和处理数据。",
                "difficulty": 0.3,
                "cognitive_level": "remember",
                "kp_id": kp_ids[0],
            },
            {
                "question_type": "multiple_choice",
                "stem": "以下哪些是操作系统的功能？",
                "answer": json.dumps({"selected_keys": ["A", "B", "C"]}),
                "options": json.dumps([
                    {"key": "A", "text": "进程管理"},
                    {"key": "B", "text": "内存管理"},
                    {"key": "C", "text": "文件管理"},
                    {"key": "D", "text": "编译程序"},
                ]),
                "analysis": "操作系统负责进程管理、内存管理、文件管理和设备管理等核心功能。",
                "difficulty": 0.5,
                "cognitive_level": "understand",
                "kp_id": kp_ids[1],
            },
            {
                "question_type": "true_false",
                "stem": "栈是一种后进先出（LIFO）的数据结构。",
                "answer": json.dumps({"value": True}),
                "analysis": "栈是后进先出的线性表，最后入栈的元素最先出栈。",
                "difficulty": 0.2,
                "cognitive_level": "remember",
                "kp_id": kp_ids[2],
            },
            {
                "question_type": "fill_blank",
                "stem": "HTTP协议默认使用的端口号是____。",
                "answer": json.dumps({"blanks": ["80"]}),
                "analysis": "HTTP协议默认使用80端口，HTTPS默认使用443端口。",
                "difficulty": 0.3,
                "cognitive_level": "remember",
                "kp_id": kp_ids[3],
            },
            {
                "question_type": "short_answer",
                "stem": "简述关系型数据库的ACID特性。",
                "answer": json.dumps({"reference": "ACID指原子性、一致性、隔离性、持久性"}),
                "analysis": "ACID是数据库事务的四个基本特性：原子性、一致性、隔离性、持久性。",
                "difficulty": 0.6,
                "cognitive_level": "understand",
                "kp_id": kp_ids[4],
            },
        ]

        for q_data in sample_questions:
            q = Question(
                tenant_id="default-tenant",
                course_id=course.id,
                question_type=q_data["question_type"],
                stem=q_data["stem"],
                answer=q_data["answer"],
                analysis=q_data["analysis"],
                difficulty=q_data["difficulty"],
                cognitive_level=q_data["cognitive_level"],
                score=2.0 if q_data["question_type"] != "short_answer" else 10.0,
                status="published",
                source="manual",
                knowledge_point_ids=json.dumps([q_data["kp_id"]]),
                quality_score=0.9,
            )
            db.add(q)
            await db.flush()
            version = QuestionVersion(
                tenant_id="default-tenant",
                question_id=q.id,
                version_number=1,
                question_type=q_data["question_type"],
                stem=q_data["stem"],
                options=q_data.get("options", "[]"),
                answer=q_data["answer"],
                analysis=q_data["analysis"],
                difficulty=q_data["difficulty"],
                cognitive_level=q_data["cognitive_level"],
                score=q.score,
            )
            db.add(version)

        # 11. 创建试卷蓝图和试卷
        bp = PaperBlueprint(
            tenant_id="default-tenant",
            course_id=course.id,
            name="计算机基础期末考试蓝图",
            total_score=100.0,
            duration_minutes=120,
            config=json.dumps({
                "sections": [
                    {"name": "单选题", "question_type": "single_choice", "count": 10, "score_per": 3},
                    {"name": "多选题", "question_type": "multiple_choice", "count": 5, "score_per": 4},
                    {"name": "判断题", "question_type": "true_false", "count": 10, "score_per": 2},
                    {"name": "填空题", "question_type": "fill_blank", "count": 5, "score_per": 2},
                ]
            }),
            status="active",
        )
        db.add(bp)
        await db.flush()

        # 创建试卷
        paper = Paper(
            tenant_id="default-tenant",
            blueprint_id=bp.id,
            course_id=course.id,
            name="计算机基础期末考试",
            total_score=100.0,
            duration_minutes=120,
            status="published",
        )
        db.add(paper)
        await db.flush()

        # 添加题目到试卷
        q_result = await db.execute(
            __import__("sqlalchemy").select(Question).where(Question.tenant_id == "default-tenant")
        )
        all_questions = q_result.scalars().all()
        for i, q in enumerate(all_questions):
            item = PaperItem(
                tenant_id="default-tenant",
                paper_id=paper.id,
                question_id=q.id,
                section_name="综合题",
                sort_order=i,
                score=q.score,
                question_snapshot=json.dumps({
                    "id": q.id,
                    "question_type": q.question_type,
                    "stem": q.stem,
                    "answer": q.answer,
                    "analysis": q.analysis,
                    "difficulty": q.difficulty,
                }),
            )
            db.add(item)

        await db.commit()

    print("演示数据初始化完成!")
    print("=" * 50)
    print("演示账号:")
    print(f"  管理员: {settings.ADMIN_USERNAME} / {settings.ADMIN_PASSWORD}")
    print("  教师:   teacher / teacher123")
    print("  学生:   student / student123")
    print("=" * 50)


if __name__ == "__main__":
    asyncio.run(seed())
