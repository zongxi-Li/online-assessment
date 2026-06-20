"""Canonical role permission templates used when provisioning accounts."""

ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {
    "ADMIN": ("*",),
    "WORKSHOP_MANAGER": (
        "workshop.manage",
        "content.create",
        "content.parse",
        "question.create",
        "question.edit",
        "question.generate",
        "question.submit",
        "paper.create",
        "paper.publish",
        "exam.create",
        "exam.publish",
        "result.read",
        "result.export",
    ),
    "WORKER": (
        "exam.participate",
        "exam.result.read",
    ),
}


def role_permissions(role_code: str) -> list[str]:
    """Return a mutable copy so callers cannot change the templates."""
    return list(ROLE_PERMISSIONS.get(role_code.upper(), ()))
