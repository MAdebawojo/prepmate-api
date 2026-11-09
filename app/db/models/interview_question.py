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

class InterviewQuestion(Base):
    __tablename__ = "interview_questions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id = Column(UUID(as_uuid=True), ForeignKey("interview_sessions.id", ondelete="CASCADE"), nullable=False)
    parent_question_id = Column(UUID(as_uuid=True), ForeignKey("interview_questions.id", ondelete="CASCADE"))
    question_text = Column(Text, nullable=False)
    category = Column(String(40), nullable=False)
    question_type = Column(String(20), nullable=False)
    sequence_number = Column(Integer, nullable=False)
    resume_path = Column(String(100))
    why_asked = Column(Text)
    ai_meta = Column(JSONB)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    session = relationship("InterviewSession", back_populates="questions")

    parent_question = relationship(
        "InterviewQuestion",
        remote_side=[id],
        back_populates="follow_up_questions"
    )

    follow_up_questions = relationship(
        "InterviewQuestion",
        back_populates="parent_question"
    )

    responses = relationship(
        "InterviewResponse",
        back_populates="question",
        cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("session_id", "sequence_number"),
        CheckConstraint(
            "category IN ('introduction_background','career_motivation','behavioural',"
            "'leadership_teamwork','problem_solving','strengths_weaknesses',"
            "'technical_role_specific','adaptability_learning',"
            "'work_ethic_professionalism','situational','closing')",
            name="ck_interview_questions_category"
        ),
        CheckConstraint(
            "question_type IN ('main','follow_up')",
            name="ck_interview_questions_type"
        ),
    )