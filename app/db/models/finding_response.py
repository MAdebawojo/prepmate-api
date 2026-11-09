import uuid

from sqlalchemy import (
    Column,
    Text,
    DateTime,
    ForeignKey,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship

from app.db.base import Base

class FindingResponse(Base):
    __tablename__ = "finding_responses"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    clarification_question_id = Column(
        UUID(as_uuid=True),
        ForeignKey("finding_clarification_questions.id", ondelete="CASCADE"),
        nullable=False
    )
    response_text = Column(Text, nullable=False)
    usable_facts = Column(JSONB)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    clarification_question = relationship(
        "FindingClarificationQuestion",
        back_populates="responses"
    )