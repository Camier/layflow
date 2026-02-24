"""Domain exception hierarchy — caught by the global handler in main.py.

Usage::

    from app.core.exceptions import NotFoundError
    raise NotFoundError("Knowledge base not found")
"""


class AppError(Exception):
    """Base for all domain exceptions.  Subclasses set *status_code*."""

    def __init__(
        self,
        message: str,
        status_code: int = 500,
        error_type: str = "AppError",
    ):
        self.message = message
        self.status_code = status_code
        self.error_type = error_type
        super().__init__(message)


class NotFoundError(AppError):
    """Resource not found (HTTP 404)."""

    def __init__(self, message: str = "Resource not found"):
        super().__init__(message, status_code=404, error_type="NotFoundError")


class DuplicateError(AppError):
    """Resource already exists (HTTP 409)."""

    def __init__(self, message: str = "Resource already exists"):
        super().__init__(message, status_code=409, error_type="DuplicateError")


class AppValidationError(AppError):
    """Request validation / business-rule violation (HTTP 400).

    Named AppValidationError to avoid collision with pydantic.ValidationError.
    """

    def __init__(self, message: str = "Validation error"):
        super().__init__(message, status_code=400, error_type="ValidationError")


class ServiceUnavailableError(AppError):
    """Downstream service unavailable (HTTP 503)."""

    def __init__(self, message: str = "Service unavailable"):
        super().__init__(message, status_code=503, error_type="ServiceUnavailableError")
