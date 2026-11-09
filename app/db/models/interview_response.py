import uuid

from sqlalchemy import (
    Column,
    String,
    Text,
    Integer,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    CheckConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship

from app.db.base import Base

class InterviewResponse(Base):
    __tablename__ = "interview_responses"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    question_id = Column(UUID(as_uuid=True), ForeignKey("interview_questions.id", ondelete="CASCADE"), nullable=False)
    attempt_number = Column(Integer, nullable=False)
    input_type = Column(String(10), nullable=False)
    response_text = Column(Text, nullable=False)
    audio_storage_path = Column(Text)
    submitted_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    question = relationship("InterviewQuestion", back_populates="responses")

    evaluation = relationship(
        "ResponseEvaluation",
        back_populates="response",
        cascade="all, delete-orphan",
        uselist=False
    )

    __table_args__ = (
        UniqueConstraint("question_id", "attempt_number"),
        CheckConstraint("input_type IN ('text','voice')", name="ck_interview_responses_input_type"),
        CheckConstraint("attempt_number >= 1", name="ck_interview_responses_attempt_number"),
    )
