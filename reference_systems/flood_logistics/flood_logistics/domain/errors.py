"""Refusals. A refused action changes no record, but the refusal itself is logged."""

from typing import Dict, Optional


class DomainError(Exception):
    """`code` is stable for programs and tests; `message` is what the operator reads."""

    def __init__(self, code: str, message: str, exception_kind: Optional[str] = None,
                 refs: Optional[Dict[str, str]] = None):
        super().__init__(message)
        self.code = code
        self.message = message
        # When set, the refusal also opens an ExceptionRecord so somebody follows up.
        self.exception_kind = exception_kind
        self.refs = refs or {}


class NotAuthorized(DomainError):
    def __init__(self, message: str = "Su rol no permite esta acción."):
        super().__init__("NOT_AUTHORIZED", message)


class NotFound(DomainError):
    def __init__(self, kind: str, record_id: str):
        super().__init__("NOT_FOUND", f"No existe {kind} {record_id}.")
