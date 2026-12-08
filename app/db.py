import os
from datetime import datetime, timezone

from sqlalchemy import JSON, Column, DateTime, Integer, String, Text, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

url = os.getenv("DATABASE_URL", "sqlite:///./decisiontrail.db")
if url.startswith("postgres://"):
    url = url.replace("postgres://", "postgresql://", 1)

engine = create_engine(url, pool_pre_ping=True, connect_args={"check_same_thread": False} if url.startswith("sqlite") else {})
SessionLocal = sessionmaker(bind=engine, autoflush=False)
Base = declarative_base()


def now():
    return datetime.now(timezone.utc)


class ReviewEvent(Base):
    """One thing an examiner did while reviewing a claim."""
    __tablename__ = "review_events"
    id = Column(Integer, primary_key=True)
    claim_id = Column(String(40), index=True)
    examiner = Column(String(20), index=True)
    event_type = Column(String(30))  # open_finding | open_document | dwell
    finding_id = Column(String(10), nullable=True)
    document_id = Column(String(10), nullable=True)
    seconds = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), default=now)


class DecisionRecord(Base):
    """Sealed, hash-chained record of a human decision."""
    __tablename__ = "decision_records"
    id = Column(Integer, primary_key=True)
    record_id = Column(String(30), unique=True)
    claim_id = Column(String(40), index=True)
    examiner = Column(String(20))
    decision = Column(String(30))
    payload = Column(JSON)
    prev_hash = Column(String(64))
    hash = Column(String(64))
    created_at = Column(DateTime(timezone=True), default=now)


class Draft(Base):
    """Latest working letter and rationale, so a review can resume."""
    __tablename__ = "drafts"
    id = Column(Integer, primary_key=True)
    claim_id = Column(String(40), index=True)
    examiner = Column(String(20))
    letter = Column(Text)
    rationale = Column(Text)
    updated_at = Column(DateTime(timezone=True), default=now, onupdate=now)


class ContradictionResolution(Base):
    """How an examiner resolved a contradiction the evidence engine surfaced."""
    __tablename__ = "contradiction_resolutions"
    id = Column(Integer, primary_key=True)
    claim_id = Column(String(40), index=True)
    examiner = Column(String(20), index=True)
    contradiction_id = Column(String(10))
    resolution = Column(String(30))  # supports_claimant | supports_ai_draft | needs_more_information
    note = Column(Text)
    created_at = Column(DateTime(timezone=True), default=now)


def init_db():
    Base.metadata.create_all(engine)
