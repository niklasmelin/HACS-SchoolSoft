"""Safe errors: never retain upstream bodies, secret URLs, or credentials."""

from enum import StrEnum


class FailureReason(StrEnum):
    """Fixed diagnostic codes; never construct these from provider content."""

    REQUEST_FAILED = "request_failed"
    HTTP_ERROR = "http_error"
    CONNECTION_FAILED = "connection_failed"
    INVALID_JSON = "invalid_json"
    UNSUPPORTED_DATA = "unsupported_data"
    AUTH_REJECTED = "authorization_rejected"
    ACCESS_DENIED = "access_denied"
    RATE_LIMITED = "rate_limited"
    INVALID_TOKEN_RESPONSE = "invalid_token_response"
    MISSING_ACCESS_TOKEN = "missing_access_token"
    MISSING_REFRESH_TOKEN = "missing_refresh_token"
    INVALID_TOKEN_EXPIRY = "invalid_token_expiry"
    MISSING_SESSION_COOKIES = "missing_session_cookies"
    GUARDIAN_ROLE_MISMATCH = "guardian_role_mismatch"
    STUDENT_IDENTITY_MISMATCH = "student_identity_mismatch"


class SchoolSoftError(Exception):
    """An upstream or protocol failure safe to display."""

    default_reason = FailureReason.REQUEST_FAILED

    def __init__(self, message, *, reason=None, http_status=None):
        super().__init__(message)
        self.reason = reason if isinstance(reason, FailureReason) else self.default_reason
        self.http_status = (
            http_status if type(http_status) is int and 100 <= http_status <= 599 else None
        )


class AuthenticationError(SchoolSoftError):
    """Guardian credentials must be renewed."""

    default_reason = FailureReason.AUTH_REJECTED


class AccessError(SchoolSoftError):
    """A specific resource or student context is refused."""

    default_reason = FailureReason.ACCESS_DENIED


class SchemaError(SchoolSoftError):
    """The provider returned an unsupported data shape."""

    default_reason = FailureReason.UNSUPPORTED_DATA


class SchoolMembershipRevoked(SchemaError):
    """A valid profile no longer authorizes the configured school."""


class RateLimitError(SchoolSoftError):
    """The provider requested a pause."""

    def __init__(self, retry_after=60):
        super().__init__("SchoolSoft rate limit; retry later", reason=FailureReason.RATE_LIMITED)
        self.retry_after = retry_after


class SchoolSelectionRequired(SchoolSoftError):
    """Several common schools require a UI selection."""

    def __init__(self, schools):
        super().__init__("Choose the school shared by all students")
        self.schools = schools
