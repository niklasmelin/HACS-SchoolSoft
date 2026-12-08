"""Safe errors: never retain upstream bodies, secret URLs, or credentials."""


class SchoolSoftError(Exception):
    """An upstream or protocol failure safe to display."""


class AuthenticationError(SchoolSoftError):
    """Guardian credentials must be renewed."""


class AccessError(SchoolSoftError):
    """A specific resource or student context is refused."""


class SchemaError(SchoolSoftError):
    """The provider returned an unsupported data shape."""


class RateLimitError(SchoolSoftError):
    """The provider requested a pause."""

    def __init__(self, retry_after=60):
        super().__init__("SchoolSoft rate limit; retry later")
        self.retry_after = retry_after


class SchoolSelectionRequired(SchoolSoftError):
    """Several common schools require a UI selection."""

    def __init__(self, schools):
        super().__init__("Choose the school shared by all students")
        self.schools = schools
