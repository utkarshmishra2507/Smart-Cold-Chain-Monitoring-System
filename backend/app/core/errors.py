"""Domain exceptions. API exception handlers translate these into HTTP responses."""

from __future__ import annotations


class DomainError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code:
            self.code = code


class NotFoundError(DomainError):
    status_code = 404
    code = "not_found"


class ConflictError(DomainError):
    status_code = 409
    code = "conflict"


class BusinessRuleError(DomainError):
    """A request that is well-formed but violates a workflow or business rule."""

    status_code = 422
    code = "business_rule_violation"


class PermissionDeniedError(DomainError):
    status_code = 403
    code = "forbidden"


class AuthenticationError(DomainError):
    status_code = 401
    code = "unauthorized"


class ServiceUnavailableError(DomainError):
    status_code = 503
    code = "service_unavailable"


class RateLimitedError(DomainError):
    status_code = 429
    code = "rate_limited"
