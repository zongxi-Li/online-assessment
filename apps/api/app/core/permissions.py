"""Canonical role permission templates used when provisioning accounts."""

ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {
    "SYSTEM_ADMIN": ("*",),
    "WORKSHOP_ADMIN": (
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
    ),
    "WORKER": (
        "exam.participate",
        "exam.result.read",
    ),
}


def role_permissions(role_code: str) -> list[str]:
    """Return a mutable copy so callers cannot change the templates."""
    aliases = {"ADMIN": "SYSTEM_ADMIN", "WORKSHOP_MANAGER": "WORKSHOP_ADMIN"}
    canonical = aliases.get(role_code.upper(), role_code.upper())
    return list(ROLE_PERMISSIONS.get(canonical, ()))
