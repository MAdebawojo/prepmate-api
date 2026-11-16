class AIOutputError(Exception):
    """The model's reply failed validation, even after one retry."""

    def __init__(self, prompt_id: str, reason: str):
        self.prompt_id = prompt_id
        self.reason = reason
        super().__init__(f"{prompt_id}: {reason}")


class AIProviderError(Exception):
    """The model provider could not be reached, or returned an error."""

    def __init__(self, message: str, *, status_code: int | None = None):
        self.status_code = status_code
        super().__init__(message)