import uuid

from sqlalchemy import (
    Column,
    String,
    Text,
    DateTime,
    ForeignKey,
    Index,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship

from app.db.base import Base

class Application(Base):
    __tablename__ = "applications"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    job_title = Column(String(200), nullable=False)
    company_name = Column(String(200), nullable=False)
    job_description = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    user = relationship("User", back_populates="applications")

    resumes = relationship(
        "Resume",
        back_populates="application",
        cascade="all, delete-orphan",
        foreign_keys="Resume.application_id"
    )

    analysis_runs = relationship(
        "AnalysisRun",
        back_populates="application",
        cascade="all, delete-orphan"
    )

    interview_sessions = relationship(
        "InterviewSession",
        back_populates="application",
        foreign_keys="InterviewSession.application_id"
    )

    __table_args__ = (
        Index("applications_user_idx", "user_id", "created_at"),
    )
