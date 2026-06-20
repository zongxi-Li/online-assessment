"""Stable business error responses for security-sensitive workflows."""

from fastapi import HTTPException


def business_error(code: str, message: str, status_code: int = 400) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})
