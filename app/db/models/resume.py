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

class Resume(Base):
    """Resume model representing a resume associated with an application."""
    __tablename__ = "resumes"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    application_id = Column(UUID(as_uuid=True), ForeignKey("applications.id", ondelete="CASCADE"), nullable=False)
    document_type = Column(String(20), nullable=False)
    version_number = Column(Integer, nullable=False)
    content = Column(JSONB)
    storage_path = Column(Text)
    source_resume_id = Column(UUID(as_uuid=True), ForeignKey("resumes.id", ondelete="SET NULL"))
    ai_meta = Column(JSONB)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    application = relationship(
        "Application",
        back_populates="resumes",
        foreign_keys=[application_id]
    )

    source_resume = relationship(
        "Resume",
        remote_side=[id],
        foreign_keys=[source_resume_id]
    )

    analysis_runs = relationship(
        "AnalysisRun",
        back_populates="resume",
        foreign_keys="AnalysisRun.resume_id"
    )

    interview_sessions = relationship(
        "InterviewSession",
        back_populates="resume",
        foreign_keys="InterviewSession.resume_id"
    )

    __table_args__ = (
        CheckConstraint(
            "document_type IN ('original','edited','tailored')",
            name="ck_resumes_document_type"
        ),
        UniqueConstraint("application_id", "version_number"),
        UniqueConstraint("id", "application_id"),
    )

