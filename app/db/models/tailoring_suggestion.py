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

class TailoringSuggestion(Base):
    __tablename__ = "tailoring_suggestions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    analysis_id = Column(UUID(as_uuid=True), ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False)
    finding_id = Column(UUID(as_uuid=True), ForeignKey("analysis_findings.id", ondelete="SET NULL"))
    section_key = Column(String(100), nullable=False)
    original_text = Column(Text, nullable=False)
    suggested_text = Column(Text, nullable=False)
    user_edited_text = Column(Text)
    status = Column(String(20), server_default=text("'pending'"), nullable=False)
    ai_meta = Column(JSONB)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    analysis = relationship("AnalysisRun", back_populates="tailoring_suggestions")
    finding = relationship("AnalysisFinding", back_populates="tailoring_suggestions")

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','accepted','edited','rejected')",
            name="ck_tailoring_suggestions_status"
        ),
    )
