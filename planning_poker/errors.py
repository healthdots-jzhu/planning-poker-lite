class AppError(Exception):
    """Base class for all expected (user-facing) errors."""
    status = 400
    code = "error"

    def __init__(self, message: str, **extra):
        super().__init__(message)
        self.message = message
        self.extra = extra

    def to_dict(self):
        return {"error": self.message, "code": self.code, **self.extra}


class ValidationError(AppError):
    status, code = 400, "validation_error"


class ConflictError(AppError):
    status, code = 409, "conflict"


class AuthRequiredError(AppError):
    status, code = 401, "auth_required"


class ForbiddenError(AppError):
    status, code = 403, "forbidden"


class NotFoundError(AppError):
    status, code = 404, "not_found"


class RateLimitedError(AppError):
    status, code = 429, "rate_limited"


class StorageError(AppError):
    status, code = 500, "storage_error"
