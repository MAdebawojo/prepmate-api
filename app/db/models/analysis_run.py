import uuid

from sqlalchemy import (
    Column,
    String,
    Text,
    Numeric,
    DateTime,
    ForeignKey,
    CheckConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship

from app.db.base import Base

class AnalysisRun(Base):
    __tablename__ = "analysis_runs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    application_id = Column(UUID(as_uuid=True), ForeignKey("applications.id", ondelete="CASCADE"), nullable=False)
    resume_id = Column(UUID(as_uuid=True), ForeignKey("resumes.id", ondelete="CASCADE"), nullable=False)
    job_description_snapshot = Column(Text, nullable=False)
    overall_score = Column(Numeric(5, 2))
    summary = Column(Text)
    report = Column(JSONB)
    progress_stage = Column(String(100))
    status = Column(String(20), server_default=text("'pending'"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    completed_at = Column(DateTime(timezone=True))

    application = relationship("Application", back_populates="analysis_runs")
    resume = relationship("Resume", back_populates="analysis_runs")

    findings = relationship(
        "AnalysisFinding",
        back_populates="analysis",
        cascade="all, delete-orphan"
    )

    tailoring_suggestions = relationship(
        "TailoringSuggestion",
        back_populates="analysis",
        cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','completed','failed')",
            name="ck_analysis_runs_status"
        ),
        CheckConstraint(
            "overall_score IS NULL OR (overall_score >= 0 AND overall_score <= 100)",
            name="ck_analysis_runs_score"
        ),
    )