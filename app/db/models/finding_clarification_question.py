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

class FindingClarificationQuestion(Base):
    __tablename__ = "finding_clarification_questions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    finding_id = Column(UUID(as_uuid=True), ForeignKey("analysis_findings.id", ondelete="CASCADE"), nullable=False)
    question_text = Column(Text, nullable=False)
    sequence_number = Column(Integer, nullable=False)
    status = Column(String(20), server_default=text("'open'"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    finding = relationship("AnalysisFinding", back_populates="clarification_questions")

    responses = relationship(
        "FindingResponse",
        back_populates="clarification_question",
        cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("finding_id", "sequence_number"),
        CheckConstraint(
            "status IN ('open','answered')",
            name="ck_clarification_question_status"
        ),
    )

