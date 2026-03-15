from sqlalchemy import Boolean, Column, Integer, String, DateTime, ForeignKey, Text, Enum as SQLEnum, UniqueConstraint
from sqlalchemy.orm import relationship
from datetime import datetime
from .database import Base
import enum

class UserRole(str, enum.Enum):
    STUDENT = "student"
    CANDIDATE = "candidate"
    ELECTION_HEAD = "election_head"

class ElectionStatus(str, enum.Enum):
    DRAFT = "draft"
    NOMINATION_OPEN = "nomination_open"
    VOTING_OPEN = "voting_open"
    CLOSED = "closed"
    RESULTS_PUBLISHED = "results_published"

class ApprovalStatus(str, enum.Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    password_hash = Column(String, nullable=False)
    full_name = Column(String, nullable=False)
    tu_registration_number = Column(String, unique=True, nullable=False)
    faculty = Column(String, nullable=False)
    year = Column(Integer, nullable=False)
    role = Column(SQLEnum(UserRole), default=UserRole.STUDENT)
    is_verified = Column(Boolean, default=False)
    is_active = Column(Boolean, default=True)
    id_card_path = Column(String)
    rejection_reason = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)
    candidate_applications = relationship("Candidate", back_populates="user")
    voter_participations = relationship("VoterParticipation", back_populates="voter")
    audit_logs = relationship("AuditLog", back_populates="user")

class Election(Base):
    __tablename__ = "elections"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    description = Column(Text)
    nomination_start = Column(DateTime, nullable=False)
    nomination_end = Column(DateTime, nullable=False)
    voting_start = Column(DateTime, nullable=False)
    voting_end = Column(DateTime, nullable=False)
    status = Column(SQLEnum(ElectionStatus), default=ElectionStatus.DRAFT)
    candidates_locked = Column(Boolean, default=False)
    created_by = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime, default=datetime.utcnow)
    results_published_at = Column(DateTime)
    positions = relationship("Position", back_populates="election", cascade="all, delete-orphan")
    voter_participations = relationship("VoterParticipation", back_populates="election")

class Position(Base):
    __tablename__ = "positions"
    id = Column(Integer, primary_key=True, index=True)
    election_id = Column(Integer, ForeignKey("elections.id"), nullable=False)
    name = Column(String, nullable=False)
    description = Column(Text)
    max_votes = Column(Integer, default=1)
    election = relationship("Election", back_populates="positions")
    candidates = relationship("Candidate", back_populates="position")
    votes = relationship("Vote", back_populates="position")

class Candidate(Base):
    __tablename__ = "candidates"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    position_id = Column(Integer, ForeignKey("positions.id"), nullable=False)
    photo_path = Column(String)
    manifesto = Column(Text)
    party_affiliation = Column(String)
    approval_status = Column(SQLEnum(ApprovalStatus), default=ApprovalStatus.PENDING)
    rejection_reason = Column(Text)
    profile_views = Column(Integer, default=0)
    applied_at = Column(DateTime, default=datetime.utcnow)
    approved_at = Column(DateTime)
    user = relationship("User", back_populates="candidate_applications")
    position = relationship("Position", back_populates="candidates")
    votes = relationship("Vote", back_populates="candidate")

class Vote(Base):
    __tablename__ = "votes"
    id = Column(Integer, primary_key=True, index=True)
    election_id = Column(Integer, ForeignKey("elections.id"), nullable=False)
    position_id = Column(Integer, ForeignKey("positions.id"), nullable=False)
    candidate_id = Column(Integer, ForeignKey("candidates.id"), nullable=False)
    voted_at = Column(DateTime, default=datetime.utcnow)
    position = relationship("Position", back_populates="votes")
    candidate = relationship("Candidate", back_populates="votes")

class VoterParticipation(Base):
    __tablename__ = "voter_participation"
    id = Column(Integer, primary_key=True, index=True)
    voter_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    election_id = Column(Integer, ForeignKey("elections.id"), nullable=False)
    voted_at = Column(DateTime, default=datetime.utcnow)
    confirmation_code = Column(String)
    __table_args__ = (UniqueConstraint('voter_id', 'election_id', name='_voter_election_uc'),)
    voter = relationship("User", back_populates="voter_participations")
    election = relationship("Election", back_populates="voter_participations")

class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True, index=True)
    action = Column(String, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"))
    election_id = Column(Integer, ForeignKey("elections.id"))
    details = Column(Text)
    ip_address = Column(String)
    timestamp = Column(DateTime, default=datetime.utcnow)
    user = relationship("User", back_populates="audit_logs")

class Notification(Base):
    __tablename__ = "notifications"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    title = Column(String, nullable=False)
    message = Column(Text, nullable=False)
    is_read = Column(Boolean, default=False)
    notification_type = Column(String, default="info")
    created_at = Column(DateTime, default=datetime.utcnow)
