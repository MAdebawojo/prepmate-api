import uuid

from sqlalchemy import (
    Column,
    Integer,
    String,
    Text,
    DateTime,
    ForeignKey,
    CheckConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship

from app.db.base import Base


class AnalysisFinding(Base):
    __tablename__ = "analysis_findings"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    analysis_id = Column(UUID(as_uuid=True), ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False)
    finding_type = Column(String(30), nullable=False)
    position = Column(Integer, nullable=False, default=0, server_default="0")
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    evidence = Column(JSONB, server_default=text("'[]'::jsonb"), nullable=False)
    related_requirement = Column(Text)
    status = Column(String(20), server_default=text("'open'"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    analysis = relationship("AnalysisRun", back_populates="findings")

    clarification_questions = relationship(
        "FindingClarificationQuestion",
        back_populates="finding",
        cascade="all, delete-orphan"
    )

    tailoring_suggestions = relationship(
        "TailoringSuggestion",
        back_populates="finding"
    )

    __table_args__ = (
        CheckConstraint(
            "finding_type IN ('strength','gap','weak_evidence','missing_keyword')",
            name="ck_analysis_findings_type"
        ),
        CheckConstraint(
            "status IN ('open','clarified','resolved','confirmed_gap','dismissed')",
            name="ck_analysis_findings_status"
        ),
    )
