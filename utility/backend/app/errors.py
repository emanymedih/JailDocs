"""Domain errors that map one-to-one onto the SPEC section 22 error envelope."""


class AppError(Exception):
    """A predictable, user-facing failure.

    ``message`` must be a static, safe sentence: it is returned to clients and stored on batch
    items, so it must never embed filesystem paths, exception text or document content.
    """

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        field_path: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.retryable = retryable
        self.field_path = field_path


def not_found(what: str) -> AppError:
    return AppError(404, "NOT_FOUND", f"{what} was not found")


def conflict(message: str, code: str = "CONFLICT") -> AppError:
    return AppError(409, code, message)


def validation(message: str, field_path: str | None = None) -> AppError:
    return AppError(422, "VALIDATION_ERROR", message, field_path=field_path)
