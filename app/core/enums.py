from enum import StrEnum


class DocumentType(StrEnum):
    ORIGINAL = "original"
    EDITED = "edited"
    TAILORED = "tailored"


class StructuringStatus(StrEnum):
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"