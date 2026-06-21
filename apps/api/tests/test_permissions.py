from app.core.permissions import role_permissions


def test_workshop_manager_permission_template_covers_visible_workflow():
    permissions = set(role_permissions("WORKSHOP_MANAGER"))

    assert {
        "workshop.manage",
        "content.create",
        "content.parse",
        "question.create",
        "question.edit",
        "question.generate",
        "question.submit",
        "paper.create",
        "paper.publish",
        "paper.export",
        "exam.create",
        "exam.publish",
        "result.read",
        "result.export",
    } <= permissions


def test_role_permission_template_returns_a_copy():
    permissions = role_permissions("WORKER")
    permissions.append("question.edit")

    assert "question.edit" not in role_permissions("WORKER")
