class BusinessError(Exception):
    """A rule violation that is reported to the client with a clear message."""

    status_code = 422

    def __init__(self, message: str, details: dict | list | None = None):
        super().__init__(message)
        self.message = message
        self.details = details


class NotFound(BusinessError):
    status_code = 404


class Forbidden(BusinessError):
    status_code = 403


class Conflict(BusinessError):
    status_code = 409


class InsufficientStock(Conflict):
    pass
