import uuid

from sqlalchemy import (
    Column,
    String,
    Text,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    CheckConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship

from app.db.base import Base

class InterviewSession(Base):
    __tablename__ = "interview_sessions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    application_id = Column(UUID(as_uuid=True), ForeignKey("applications.id", ondelete="SET NULL"))
    resume_id = Column(UUID(as_uuid=True), ForeignKey("resumes.id", ondelete="SET NULL"))
    mode = Column(String(10), nullable=False)
    context_type = Column(String(20), nullable=False)
    target_role = Column(String(200))
    company_name = Column(String(200))
    job_description_snapshot = Column(Text)
    resume_content_snapshot = Column(JSONB)
    question_plan = Column(JSONB)
    status = Column(String(20), server_default=text("'in_progress'"), nullable=False)
    summary = Column(JSONB)
    started_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    completed_at = Column(DateTime(timezone=True))

    user = relationship("User", back_populates="interview_sessions")

    application = relationship(
        "Application",
        back_populates="interview_sessions",
        foreign_keys=[application_id]
    )

    resume = relationship(
        "Resume",
        back_populates="interview_sessions",
        foreign_keys=[resume_id]
    )

    questions = relationship(
        "InterviewQuestion",
        back_populates="session",
        cascade="all, delete-orphan"
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["resume_id", "application_id"],
            ["resumes.id", "resumes.application_id"],
            ondelete="SET NULL",
            name="fk_interview_sessions_resume_application"
        ),
        CheckConstraint("mode IN ('coach','mock')", name="ck_interview_sessions_mode"),
        CheckConstraint("context_type IN ('application','general')", name="ck_interview_sessions_context"),
        CheckConstraint("status IN ('in_progress','completed','abandoned')", name="ck_interview_sessions_status"),
    )

