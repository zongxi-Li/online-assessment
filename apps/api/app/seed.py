"""初始化演示数据 - 创建默认租户、管理员、角色、课程和示例题目（幂等）"""

import asyncio
import json

from sqlalchemy import select

from app.core.security import hash_password
from app.database import Base, async_session_factory, engine
from app.models.content import Course, KnowledgePoint
from app.models.identity import Class, Organization, Role, Tenant, User
from app.models.paper import Paper, PaperBlueprint, PaperItem
from app.models.question import Question, QuestionVersion
from app.services.question_service import build_question_snapshot


async def get_or_create(db, model, defaults=None, **kwargs):
    """幂等获取或创建"""
    result = await db.execute(select(model).where(*[getattr(model, k) == v for k, v in kwargs.items()]))
    obj = result.scalar_one_or_none()
    if obj is not None:
        return obj, False
    obj = model(**kwargs)
    if defaults:
        for k, v in defaults.items():
            setattr(obj, k, v)
    db.add(obj)
    await db.flush()
    return obj, True


async def seed():
    print("开始初始化演示数据（幂等模式）...")

    # 创建表（开发模式）
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    print("数据库表已就绪")

    async with async_session_factory() as db:
        from app.config import settings

        # 1. 创建默认租户
        tenant, created = await get_or_create(
            db,
            Tenant,
            id="default-tenant",
            defaults={"name": "演示机构", "code": "demo", "status": "active", "max_users": 10000},
        )
        if created:
            print(f"  创建租户: {tenant.name}")
        else:
            print(f"  租户已存在: {tenant.name}")

        # 2. 创建组织
        org, created = await get_or_create(
            db,
            Organization,
            tenant_id="default-tenant",
            code="HQ",
            defaults={"name": "总部", "path": "/HQ", "org_type": "school"},
        )
        if created:
            print(f"  创建组织: {org.name}")

        # 3. 创建角色
        role_defs = [
            ("admin", "机构管理员", ["*"], True),
            (
                "teacher",
                "教师",
                [
                    "exam.create",
                    "exam.publish",
                    "class.read",
                    "class.manage",
                    "question.read",
                    "report.class",
                    "content.read",
                ],
                False,
            ),
            (
                "question_writer",
                "命题人",
                [
                    "content.create",
                    "content.parse",
                    "question.generate",
                    "question.create",
                    "question.edit",
                    "paper.create",
                ],
                False,
            ),
            (
                "reviewer",
                "审核人",
                ["question.review", "question.publish", "style.evaluate", "paper.review", "grading.review"],
                False,
            ),
            ("student", "学生", ["exam.participate", "learning.read", "learning.update"], False),
        ]
        for code, name, perms, is_sys in role_defs:
            role, created = await get_or_create(
                db,
                Role,
                tenant_id="default-tenant",
                code=code,
                defaults={"name": name, "permissions": json.dumps(perms), "is_system": is_sys},
            )
            if created:
                print(f"  创建角色: {name}")

        # 4. 创建管理员
        admin, created = await get_or_create(
            db,
            User,
            tenant_id="default-tenant",
            username=settings.ADMIN_USERNAME,
            defaults={
                "display_name": "系统管理员",
                "email": settings.ADMIN_EMAIL,
                "hashed_password": hash_password(settings.ADMIN_PASSWORD),
                "user_type": "admin",
                "role_code": "admin",
                "organization_id": org.id,
                "is_super_admin": True,
                "permissions": json.dumps(["*"]),
            },
        )
        if created:
            print(f"  创建管理员: {admin.username}")

        # 5. 创建教师
        teacher, created = await get_or_create(
            db,
            User,
            tenant_id="default-tenant",
            username="teacher",
            defaults={
                "display_name": "张老师",
                "hashed_password": hash_password("teacher123"),
                "user_type": "teacher",
                "role_code": "teacher",
                "organization_id": org.id,
                "permissions": json.dumps(
                    [
                        "exam.create",
                        "exam.publish",
                        "class.read",
                        "class.manage",
                        "question.read",
                        "report.class",
                        "content.read",
                    ]
                ),
            },
        )
        if created:
            print(f"  创建教师: {teacher.username}")

        # 6. 创建学生
        student, created = await get_or_create(
            db,
            User,
            tenant_id="default-tenant",
            username="student",
            defaults={
                "display_name": "李同学",
                "hashed_password": hash_password("student123"),
                "user_type": "student",
                "role_code": "student",
                "organization_id": org.id,
                "permissions": json.dumps(["exam.participate", "learning.read", "learning.update"]),
            },
        )
        if created:
            print(f"  创建学生: {student.username}")

        # 7. 创建班级
        cls, created = await get_or_create(
            db,
            Class,
            tenant_id="default-tenant",
            code="2026-1",
            defaults={
                "organization_id": org.id,
                "name": "2026级一班",
                "course_name": "计算机基础",
                "teacher_id": teacher.id,
                "student_count": 1,
            },
        )
        if created:
            print(f"  创建班级: {cls.name}")

        # 8. 创建课程
        course, created = await get_or_create(
            db,
            Course,
            tenant_id="default-tenant",
            code="CS101",
            defaults={"name": "计算机基础", "description": "计算机基础知识课程"},
        )
        if created:
            print(f"  创建课程: {course.name}")

        # 9. 创建知识点
        kp_defs = [
            ("计算机组成原理", 5),
            ("操作系统基础", 5),
            ("数据结构", 4),
            ("网络基础", 4),
            ("数据库概念", 3),
        ]
        kp_ids = []
        for kp_name, importance in kp_defs:
            kp, created = await get_or_create(
                db,
                KnowledgePoint,
                tenant_id="default-tenant",
                course_id=course.id,
                name=kp_name,
                defaults={
                    "importance": importance,
                    "cognitive_levels": json.dumps(["remember", "understand", "apply"]),
                    "status": "confirmed",
                },
            )
            kp_ids.append(kp.id)
            if created:
                print(f"  创建知识点: {kp_name}")

        # 10. 创建示例题目（按题干去重）
        sample_questions = [
            {
                "question_type": "single_choice",
                "stem": "计算机的中央处理器是以下哪个部件？",
                "answer": json.dumps({"selected_keys": ["A"]}),
                "options": json.dumps(
                    [
                        {"key": "A", "text": "CPU"},
                        {"key": "B", "text": "内存"},
                        {"key": "C", "text": "硬盘"},
                        {"key": "D", "text": "显卡"},
                    ]
                ),
                "analysis": "CPU（中央处理器）是计算机的核心部件，负责执行指令和处理数据。",
                "difficulty": 0.3,
                "cognitive_level": "remember",
                "kp_id": kp_ids[0],
            },
            {
                "question_type": "multiple_choice",
                "stem": "以下哪些是操作系统的功能？",
                "answer": json.dumps({"selected_keys": ["A", "B", "C"]}),
                "options": json.dumps(
                    [
                        {"key": "A", "text": "进程管理"},
                        {"key": "B", "text": "内存管理"},
                        {"key": "C", "text": "文件管理"},
                        {"key": "D", "text": "编译程序"},
                    ]
                ),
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
            q, created = await get_or_create(
                db,
                Question,
                tenant_id="default-tenant",
                stem=q_data["stem"],
                defaults={
                    "course_id": course.id,
                    "question_type": q_data["question_type"],
                    "answer": q_data["answer"],
                    "analysis": q_data["analysis"],
                    "difficulty": q_data["difficulty"],
                    "cognitive_level": q_data["cognitive_level"],
                    "score": 2.0 if q_data["question_type"] != "short_answer" else 10.0,
                    "status": "published",
                    "source": "manual",
                    "knowledge_point_ids": json.dumps([q_data["kp_id"]]),
                    "quality_score": 0.9,
                },
            )
            if created:
                print(f"  创建题目: {q_data['stem'][:20]}...")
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
        bp, created = await get_or_create(
            db,
            PaperBlueprint,
            tenant_id="default-tenant",
            name="计算机基础期末考试蓝图",
            defaults={
                "course_id": course.id,
                "total_score": 100.0,
                "duration_minutes": 120,
                "config": json.dumps(
                    {
                        "sections": [
                            {"name": "单选题", "question_type": "single_choice", "count": 10, "score_per": 3},
                            {"name": "多选题", "question_type": "multiple_choice", "count": 5, "score_per": 4},
                            {"name": "判断题", "question_type": "true_false", "count": 10, "score_per": 2},
                            {"name": "填空题", "question_type": "fill_blank", "count": 5, "score_per": 2},
                        ]
                    }
                ),
                "status": "active",
            },
        )
        if created:
            print(f"  创建试卷蓝图: {bp.name}")

        paper, created = await get_or_create(
            db,
            Paper,
            tenant_id="default-tenant",
            name="计算机基础期末考试",
            defaults={
                "blueprint_id": bp.id,
                "course_id": course.id,
                "total_score": 100.0,
                "duration_minutes": 120,
                "status": "published",
            },
        )
        if created:
            print(f"  创建试卷: {paper.name}")
            # 添加题目到试卷
            q_result = await db.execute(select(Question).where(Question.tenant_id == "default-tenant"))
            all_questions = q_result.scalars().all()
            for i, q in enumerate(all_questions):
                item = PaperItem(
                    tenant_id="default-tenant",
                    paper_id=paper.id,
                    question_id=q.id,
                    section_name="综合题",
                    sort_order=i,
                    score=q.score,
                    question_snapshot=json.dumps(await build_question_snapshot(db, q)),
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
