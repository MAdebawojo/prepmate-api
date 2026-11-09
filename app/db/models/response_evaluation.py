import uuid

from sqlalchemy import (
    Column,
    Text,
    SmallInteger,
    DateTime,
    ForeignKey,
    CheckConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship

from app.db.base import Base

class ResponseEvaluation(Base):
    __tablename__ = "response_evaluations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    response_id = Column(UUID(as_uuid=True), ForeignKey("interview_responses.id", ondelete="CASCADE"), nullable=False, unique=True)
    relevance_score = Column(SmallInteger, nullable=False)
    specificity_score = Column(SmallInteger, nullable=False)
    structure_score = Column(SmallInteger, nullable=False)
    communication_score = Column(SmallInteger, nullable=False)
    overall_feedback = Column(Text, nullable=False)
    strengths = Column(JSONB, server_default=text("'[]'::jsonb"), nullable=False)
    improvement_areas = Column(JSONB, server_default=text("'[]'::jsonb"), nullable=False)
    recommendations = Column(JSONB, server_default=text("'[]'::jsonb"), nullable=False)
    ai_meta = Column(JSONB)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    response = relationship("InterviewResponse", back_populates="evaluation")

    __table_args__ = (
        CheckConstraint("relevance_score BETWEEN 1 AND 5", name="ck_eval_relevance"),
        CheckConstraint("specificity_score BETWEEN 1 AND 5", name="ck_eval_specificity"),
        CheckConstraint("structure_score BETWEEN 1 AND 5", name="ck_eval_structure"),
        CheckConstraint("communication_score BETWEEN 1 AND 5", name="ck_eval_communication"),
    )