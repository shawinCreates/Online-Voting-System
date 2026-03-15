from sqlalchemy.orm import Session
from sqlalchemy import and_, func
from typing import List, Optional
from datetime import datetime
import uuid

from .models import (
    User, UserRole, Election, Position, Candidate, Vote,
    VoterParticipation, AuditLog, ElectionStatus, ApprovalStatus, Notification
)
from . import schemas
from .security import get_password_hash

# ---------- User CRUD ----------
def create_user(db: Session, user: schemas.UserCreate, id_card_path: str) -> User:
    db_user = User(
        email=user.email,
        password_hash=get_password_hash(user.password),
        full_name=user.full_name,
        tu_registration_number=user.tu_registration_number,
        faculty=user.faculty,
        year=user.year,
        id_card_path=id_card_path
    )
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    return db_user

def get_user_by_email(db: Session, email: str) -> Optional[User]:
    return db.query(User).filter(User.email == email).first()

def get_user_by_tu_number(db: Session, tu_number: str) -> Optional[User]:
    return db.query(User).filter(User.tu_registration_number == tu_number).first()

def get_all_students(db: Session) -> List[User]:
    return db.query(User).filter(User.role.in_([UserRole.STUDENT, UserRole.CANDIDATE]), User.is_active == True).all()

def get_pending_students(db: Session, skip: int = 0, limit: int = 100) -> List[User]:
    return db.query(User).filter(
        User.is_verified == False,
        User.is_active == True,
        User.role.in_([UserRole.STUDENT, UserRole.CANDIDATE])
    ).offset(skip).limit(limit).all()

def verify_student(db: Session, user_id: int, admin_id: int, ip: str = None) -> User:
    user = db.query(User).filter(User.id == user_id).first()
    if user:
        user.is_verified = True
        log = AuditLog(action="STUDENT_VERIFIED", user_id=admin_id, details=f"Verified student {user.full_name} (ID: {user.id})", ip_address=ip)
        db.add(log)
        # Notification
        notif = Notification(user_id=user_id, title="Account Verified", message="Your student account has been verified. You can now participate in elections.", notification_type="success")
        db.add(notif)
        db.commit()
        db.refresh(user)
    return user

def reject_student(db: Session, user_id: int, admin_id: int, reason: str = None, ip: str = None) -> bool:
    user = db.query(User).filter(User.id == user_id).first()
    if user:
        user.is_active = False
        user.rejection_reason = reason
        log = AuditLog(action="STUDENT_REJECTED", user_id=admin_id, details=f"Rejected student {user.full_name} (ID: {user.id}). Reason: {reason}", ip_address=ip)
        db.add(log)
        notif = Notification(user_id=user_id, title="Registration Not Approved", message=f"Your student registration was not approved. {reason or ''}", notification_type="warning")
        db.add(notif)
        db.commit()
        return True
    return False

# ---------- Election CRUD ----------
def create_election(db: Session, election: schemas.ElectionCreate, admin_id: int) -> Election:
    db_election = Election(
        name=election.name, description=election.description,
        nomination_start=election.nomination_start, nomination_end=election.nomination_end,
        voting_start=election.voting_start, voting_end=election.voting_end,
        created_by=admin_id
    )
    db.add(db_election)
    db.flush()
    for pos in election.positions:
        db.add(Position(election_id=db_election.id, name=pos.name, description=pos.description, max_votes=pos.max_votes))
    log = AuditLog(action="ELECTION_CREATED", user_id=admin_id, election_id=db_election.id, details=f"Created election: {election.name}")
    db.add(log)
    db.commit()
    db.refresh(db_election)
    return db_election

def get_election(db: Session, election_id: int) -> Optional[Election]:
    return db.query(Election).filter(Election.id == election_id).first()

def get_elections(db: Session, skip: int = 0, limit: int = 100) -> List[Election]:
    return db.query(Election).offset(skip).limit(limit).all()

def get_active_elections(db: Session) -> List[Election]:
    return db.query(Election).filter(Election.status.in_([ElectionStatus.VOTING_OPEN, ElectionStatus.NOMINATION_OPEN])).all()

def update_election_status(db: Session, election_id: int, status: ElectionStatus, admin_id: int, ip: str = None) -> Election:
    election = get_election(db, election_id)
    if election:
        old_status = election.status
        # Enforce valid transitions
        valid_transitions = {
            ElectionStatus.DRAFT: [ElectionStatus.NOMINATION_OPEN],
            ElectionStatus.NOMINATION_OPEN: [ElectionStatus.VOTING_OPEN, ElectionStatus.DRAFT],
            ElectionStatus.VOTING_OPEN: [ElectionStatus.CLOSED],
            ElectionStatus.CLOSED: [ElectionStatus.RESULTS_PUBLISHED],
            ElectionStatus.RESULTS_PUBLISHED: []
        }
        if status not in valid_transitions.get(old_status, []):
            raise ValueError(f"Invalid status transition from {old_status} to {status}")
        election.status = status
        if status == ElectionStatus.RESULTS_PUBLISHED:
            election.results_published_at = datetime.utcnow()
        log = AuditLog(action="ELECTION_STATUS_CHANGED", user_id=admin_id, election_id=election_id,
                      details=f"Status changed from {old_status} to {status}", ip_address=ip)
        db.add(log)
        # Notify all verified students when voting opens or results published
        if status in [ElectionStatus.VOTING_OPEN, ElectionStatus.RESULTS_PUBLISHED]:
            students = db.query(User).filter(User.is_verified == True, User.is_active == True, User.role.in_([UserRole.STUDENT, UserRole.CANDIDATE])).all()
            if status == ElectionStatus.VOTING_OPEN:
                title, msg, ntype = "Voting Has Started!", f"Voting is now open for '{election.name}'. Cast your vote before it closes.", "info"
            else:
                title, msg, ntype = "Results Published!", f"Results for '{election.name}' have been published. Check the results page.", "success"
            for s in students:
                db.add(Notification(user_id=s.id, title=title, message=msg, notification_type=ntype))
        db.commit()
        db.refresh(election)
    return election

def lock_candidates(db: Session, election_id: int, admin_id: int) -> Election:
    election = get_election(db, election_id)
    if election:
        election.candidates_locked = True
        log = AuditLog(action="CANDIDATES_LOCKED", user_id=admin_id, election_id=election_id, details="Candidate list locked")
        db.add(log)
        db.commit()
        db.refresh(election)
    return election

# ---------- Candidate CRUD ----------
def create_candidate_application(db: Session, user_id: int, candidate: schemas.CandidateCreate, photo_path: str) -> Candidate:
    # Check not already applied
    existing = db.query(Candidate).filter(Candidate.user_id == user_id, Candidate.position_id == candidate.position_id).first()
    if existing:
        raise ValueError("Already applied for this position")
    # Validate the position exists and the election is in nomination_open and not locked
    position = db.query(Position).filter(Position.id == candidate.position_id).first()
    if not position:
        raise ValueError("Position not found")
    election = db.query(Election).filter(Election.id == position.election_id).first()
    if not election:
        raise ValueError("Election not found")
    if election.status != ElectionStatus.NOMINATION_OPEN:
        raise ValueError("Nominations are not currently open for this election")
    if election.candidates_locked:
        raise ValueError("The candidate list for this election has been locked")
    db_candidate = Candidate(
        user_id=user_id, position_id=candidate.position_id,
        manifesto=candidate.manifesto, party_affiliation=candidate.party_affiliation,
        photo_path=photo_path
    )
    db.add(db_candidate)
    db.flush()
    log = AuditLog(action="CANDIDACY_APPLIED", user_id=user_id, election_id=election.id, details=f"Applied for position '{position.name}' (ID: {candidate.position_id})")
    db.add(log)
    db.commit()
    db.refresh(db_candidate)
    return db_candidate

def get_pending_candidates(db: Session, election_id: Optional[int] = None) -> List[Candidate]:
    query = db.query(Candidate).filter(Candidate.approval_status == ApprovalStatus.PENDING)
    if election_id:
        query = query.join(Position).filter(Position.election_id == election_id)
    return query.all()

def get_all_candidates(db: Session, election_id: Optional[int] = None) -> List[Candidate]:
    query = db.query(Candidate)
    if election_id:
        query = query.join(Position).filter(Position.election_id == election_id)
    return query.all()

def get_approved_candidates(db: Session, position_id: int) -> List[Candidate]:
    return db.query(Candidate).filter(Candidate.position_id == position_id, Candidate.approval_status == ApprovalStatus.APPROVED).all()

def approve_candidate(db: Session, candidate_id: int, admin_id: int) -> Candidate:
    candidate = db.query(Candidate).filter(Candidate.id == candidate_id).first()
    if candidate:
        candidate.approval_status = ApprovalStatus.APPROVED
        candidate.approved_at = datetime.utcnow()
        log = AuditLog(action="CANDIDATE_APPROVED", user_id=admin_id, details=f"Approved candidate ID {candidate_id}")
        db.add(log)
        notif = Notification(user_id=candidate.user_id, title="Candidacy Approved!", message=f"Your candidacy application for '{candidate.position.name}' has been approved.", notification_type="success")
        db.add(notif)
        db.commit()
        db.refresh(candidate)
    return candidate

def reject_candidate(db: Session, candidate_id: int, admin_id: int, reason: str = None) -> Candidate:
    candidate = db.query(Candidate).filter(Candidate.id == candidate_id).first()
    if candidate:
        candidate.approval_status = ApprovalStatus.REJECTED
        candidate.rejection_reason = reason
        log = AuditLog(action="CANDIDATE_REJECTED", user_id=admin_id, details=f"Rejected candidate ID {candidate_id}. Reason: {reason}")
        db.add(log)
        notif = Notification(user_id=candidate.user_id, title="Candidacy Not Approved", message=f"Your candidacy for '{candidate.position.name}' was not approved. {reason or ''}", notification_type="warning")
        db.add(notif)
        db.commit()
        db.refresh(candidate)
    return candidate

def increment_profile_views(db: Session, candidate_id: int):
    candidate = db.query(Candidate).filter(Candidate.id == candidate_id).first()
    if candidate:
        candidate.profile_views += 1
        db.commit()

# ---------- Voting CRUD ----------
def has_user_voted(db: Session, user_id: int, election_id: int) -> bool:
    return db.query(VoterParticipation).filter(VoterParticipation.voter_id == user_id, VoterParticipation.election_id == election_id).first() is not None

def get_participation(db: Session, user_id: int, election_id: int) -> Optional[VoterParticipation]:
    return db.query(VoterParticipation).filter(VoterParticipation.voter_id == user_id, VoterParticipation.election_id == election_id).first()

def cast_ballot(db: Session, user_id: int, ballot: schemas.BallotSubmit, ip: str = None) -> schemas.VoteConfirmation:
    if has_user_voted(db, user_id, ballot.election_id):
        raise ValueError("You have already voted in this election")
    election = get_election(db, ballot.election_id)
    if not election or election.status != ElectionStatus.VOTING_OPEN:
        raise ValueError("Election is not open for voting")

    # Validate votes: candidates must belong to stated positions, which must belong to this election
    # Also enforce max_votes per position
    position_vote_counts: dict = {}
    for vote in ballot.votes:
        # Verify candidate exists, is approved, and belongs to the stated position
        candidate = db.query(Candidate).filter(
            Candidate.id == vote.candidate_id,
            Candidate.position_id == vote.position_id,
            Candidate.approval_status == ApprovalStatus.APPROVED
        ).first()
        if not candidate:
            raise ValueError(f"Candidate {vote.candidate_id} is not an approved candidate for position {vote.position_id}")
        # Verify position belongs to the election
        position = db.query(Position).filter(
            Position.id == vote.position_id,
            Position.election_id == ballot.election_id
        ).first()
        if not position:
            raise ValueError(f"Position {vote.position_id} does not belong to this election")
        # Track per-position vote counts
        position_vote_counts[vote.position_id] = position_vote_counts.get(vote.position_id, 0) + 1
        if position_vote_counts[vote.position_id] > position.max_votes:
            raise ValueError(f"You can only select up to {position.max_votes} candidate(s) for position '{position.name}'")

    try:
        for vote in ballot.votes:
            db.add(Vote(election_id=ballot.election_id, position_id=vote.position_id, candidate_id=vote.candidate_id))
        code = f"VT-{str(uuid.uuid4())[:8].upper()}"
        participation = VoterParticipation(voter_id=user_id, election_id=ballot.election_id, confirmation_code=code)
        db.add(participation)
        log = AuditLog(action="VOTE_CAST", user_id=user_id, election_id=ballot.election_id, details="Vote cast successfully", ip_address=ip)
        db.add(log)
        db.commit()
        return schemas.VoteConfirmation(confirmation_code=code, timestamp=datetime.utcnow(), message="Your vote has been recorded and cannot be changed.")
    except Exception as e:
        db.rollback()
        raise e

# ---------- Results CRUD ----------
def get_election_results(db: Session, election_id: int) -> schemas.ElectionResults:
    election = get_election(db, election_id)
    if not election:
        raise ValueError("Election not found")
    total_eligible = db.query(User).filter(
        User.is_verified == True,
        User.is_active == True,
        User.role.in_([UserRole.STUDENT, UserRole.CANDIDATE])
    ).count()
    total_votes_cast = db.query(VoterParticipation).filter(VoterParticipation.election_id == election_id).count()
    turnout_percentage = (total_votes_cast / total_eligible * 100) if total_eligible > 0 else 0
    position_results = []
    for position in election.positions:
        vote_counts = db.query(
            Candidate.id, Candidate.user_id, Candidate.party_affiliation, Candidate.photo_path,
            User.full_name, func.count(Vote.id).label('vote_count')
        ).join(Vote, Vote.candidate_id == Candidate.id).join(User, User.id == Candidate.user_id).filter(
            Vote.position_id == position.id, Vote.election_id == election_id
        ).group_by(Candidate.id, Candidate.user_id, Candidate.party_affiliation, Candidate.photo_path, User.full_name).all()
        
        # Also include candidates with 0 votes
        approved = db.query(Candidate).filter(Candidate.position_id == position.id, Candidate.approval_status == ApprovalStatus.APPROVED).all()
        voted_ids = {r.id for r in vote_counts}
        all_rows = list(vote_counts)
        for c in approved:
            if c.id not in voted_ids:
                all_rows.append(type('R', (), {'id': c.id, 'user_id': c.user_id, 'party_affiliation': c.party_affiliation, 'photo_path': c.photo_path, 'full_name': c.user.full_name, 'vote_count': 0})())
        
        total_position_votes = sum(r.vote_count for r in all_rows)
        sorted_rows = sorted(all_rows, key=lambda x: x.vote_count, reverse=True)
        max_votes_pos = position.max_votes
        candidate_results = []
        for i, row in enumerate(sorted_rows):
            pct = (row.vote_count / total_position_votes * 100) if total_position_votes > 0 else 0
            is_winner = i < max_votes_pos and row.vote_count > 0
            candidate_results.append(schemas.CandidateResult(
                candidate_id=row.id, candidate_name=row.full_name, photo_path=row.photo_path,
                party_affiliation=row.party_affiliation, vote_count=row.vote_count,
                percentage=round(pct, 2), is_winner=is_winner
            ))
        position_results.append(schemas.PositionResult(
            position_id=position.id, position_name=position.name, max_votes=max_votes_pos,
            candidates=candidate_results, total_votes=total_position_votes
        ))
    return schemas.ElectionResults(
        election_id=election.id, election_name=election.name,
        total_eligible_voters=total_eligible, total_votes_cast=total_votes_cast,
        turnout_percentage=round(turnout_percentage, 2), positions=position_results,
        published_at=election.results_published_at
    )

def get_candidate_vote_count(db: Session, candidate_id: int) -> int:
    return db.query(Vote).filter(Vote.candidate_id == candidate_id).count()

# ---------- Audit CRUD ----------
def get_audit_logs(db: Session, skip: int = 0, limit: int = 100) -> List[AuditLog]:
    return db.query(AuditLog).order_by(AuditLog.timestamp.desc()).offset(skip).limit(limit).all()

def get_election_audit_logs(db: Session, election_id: int) -> List[AuditLog]:
    return db.query(AuditLog).filter(AuditLog.election_id == election_id).order_by(AuditLog.timestamp.desc()).all()

# ---------- Notifications CRUD ----------
def get_user_notifications(db: Session, user_id: int, limit: int = 20) -> List[Notification]:
    return db.query(Notification).filter(Notification.user_id == user_id).order_by(Notification.created_at.desc()).limit(limit).all()

def mark_notifications_read(db: Session, user_id: int):
    db.query(Notification).filter(Notification.user_id == user_id, Notification.is_read == False).update({'is_read': True})
    db.commit()

# ---------- Stats ----------
def get_admin_stats(db: Session) -> dict:
    return {
        "total_students": db.query(User).filter(User.role.in_([UserRole.STUDENT, UserRole.CANDIDATE]), User.is_active == True).count(),
        "pending_verifications": db.query(User).filter(User.is_verified == False, User.is_active == True, User.role.in_([UserRole.STUDENT, UserRole.CANDIDATE])).count(),
        "verified_students": db.query(User).filter(User.is_verified == True, User.is_active == True).count(),
        "total_elections": db.query(Election).count(),
        "active_elections": db.query(Election).filter(Election.status == ElectionStatus.VOTING_OPEN).count(),
        "pending_candidates": db.query(Candidate).filter(Candidate.approval_status == ApprovalStatus.PENDING).count(),
        "total_votes_cast": db.query(VoterParticipation).count(),
    }
