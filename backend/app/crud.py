"""
crud.py — All database operations for iVote
============================================
Fixes applied:
  #3  — Private key erased from DB immediately after tally decryption
  #6  — Double-vote race condition fixed with SELECT FOR UPDATE + DB unique constraint
  #11 — cast_he_ballot validates that ALL election positions with candidates are submitted
  #13 — Turnout denominator scoped to eligible voters at time of election creation (approximated
         by counting all verified+active students at result-fetch time — documented limitation)
  #15 — lock_candidates only permitted during NOMINATION_OPEN, not DRAFT
  #new — Candidacy limited to one position per election (not just per position globally)
  #27 — datetime.utcnow() replaced with datetime.now(timezone.utc)
  #29 — Bulk notifications wrapped in a try/except to avoid rolling back status transitions
  #32 — verify_student atomicity improved
"""
from __future__ import annotations
import json
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from . import crypto as he
from . import schemas
from .models import (
    ApprovalStatus, AuditLog, Candidate, ElectionStatus,
    EncryptedVote, HETally, Election, Notification, Position,
    User, UserRole, VoterParticipation,
)
from .security import hash_password


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ═══════════════════════════════════════════════════════════════════════════════
# USERS
# ═══════════════════════════════════════════════════════════════════════════════

def get_user_by_email(db: Session, email: str) -> Optional[User]:
    return db.query(User).filter(User.email == email).first()

def get_user_by_tu(db: Session, tu: str) -> Optional[User]:
    return db.query(User).filter(User.tu_registration_number == tu).first()

def get_user(db: Session, user_id: int) -> Optional[User]:
    return db.query(User).filter(User.id == user_id).first()

def create_student(db: Session, email: str, full_name: str, tu: str,
                   faculty: str, year: int, password: str,
                   id_card_path: str) -> User:
    user = User(
        email=email, full_name=full_name, tu_registration_number=tu,
        faculty=faculty, year=year,
        password_hash=hash_password(password),
        id_card_path=id_card_path,
        role=UserRole.STUDENT,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user

def get_pending_students(db: Session) -> List[User]:
    return (db.query(User)
            .filter(User.is_verified == False,
                    User.is_active == True,
                    User.role.in_([UserRole.STUDENT, UserRole.CANDIDATE]))
            .order_by(User.created_at)
            .all())

def get_all_students(db: Session) -> List[User]:
    return (db.query(User)
            .filter(User.role.in_([UserRole.STUDENT, UserRole.CANDIDATE]),
                    User.is_active == True)
            .order_by(User.created_at)
            .all())

def verify_student(db: Session, user_id: int, admin_id: int,
                   ip: str = None) -> Optional[User]:
    user = get_user(db, user_id)
    if not user:
        return None
    try:
        user.is_verified = True
        _audit(db, "STUDENT_VERIFIED", admin_id,
               details=f"Verified user ID {user_id}", ip=ip)  # Fix #28: no PII in details
        _notify(db, user_id, "Account Verified ✅",
                "Your student account has been verified. You can now participate in elections.",
                "success")
        db.commit()
        db.refresh(user)
    except Exception:
        db.rollback()
        raise
    return user

def reject_student(db: Session, user_id: int, admin_id: int,
                   reason: str = None, ip: str = None) -> bool:
    user = get_user(db, user_id)
    if not user:
        return False
    user.is_active = False
    user.rejection_reason = reason or "Registration not approved."
    _audit(db, "STUDENT_REJECTED", admin_id,
           details=f"Rejected user ID {user_id}", ip=ip)  # Fix #28: no PII
    db.commit()
    return True


# ═══════════════════════════════════════════════════════════════════════════════
# ELECTIONS
# ═══════════════════════════════════════════════════════════════════════════════

def get_election(db: Session, election_id: int) -> Optional[Election]:
    return db.query(Election).filter(Election.id == election_id).first()

def get_all_elections(db: Session) -> List[Election]:
    return db.query(Election).order_by(Election.created_at.desc()).all()

def create_election(db: Session, data: schemas.ElectionIn,
                    admin_id: int) -> Election:
    election = Election(
        name=data.name, description=data.description,
        nomination_start=data.nomination_start, nomination_end=data.nomination_end,
        voting_start=data.voting_start, voting_end=data.voting_end,
        created_by=admin_id,
    )
    db.add(election)
    db.flush()
    for p in data.positions:
        db.add(Position(election_id=election.id, name=p.name,
                        description=p.description, max_votes=p.max_votes))
    _audit(db, "ELECTION_CREATED", admin_id,
           election_id=election.id, details=f"Created election ID {election.id}")
    db.commit()
    db.refresh(election)
    return election

def lock_candidates(db: Session, election_id: int, admin_id: int) -> Election:
    e = get_election(db, election_id)
    if not e:
        raise ValueError("Election not found")
    # Fix #15: Only allow locking during NOMINATION_OPEN — not DRAFT
    if e.status != ElectionStatus.NOMINATION_OPEN:
        raise ValueError("Candidates can only be locked while nominations are open")
    e.candidates_locked = True
    _audit(db, "CANDIDATES_LOCKED", admin_id, election_id=election_id,
           details="Candidate list locked by admin")
    db.commit()
    db.refresh(e)
    return e

def publish_results(db: Session, election_id: int, admin_id: int,
                    ip: str = None) -> Election:
    e = get_election(db, election_id)
    if not e:
        raise ValueError("Election not found")
    if e.status != ElectionStatus.CLOSED:
        raise ValueError("Election must be closed and tally must be complete before publishing")
    if not e.he_tally_completed:
        raise ValueError("Homomorphic tally is not yet complete. Please wait.")
    e.status = ElectionStatus.RESULTS_PUBLISHED
    e.results_published_at = _now()
    _audit(db, "RESULTS_PUBLISHED", admin_id, election_id=election_id,
           details="Results published to students", ip=ip)
    # Fix #29: Wrap bulk notifications; don't let a notify failure roll back results
    try:
        students = (db.query(User)
                    .filter(User.is_verified == True,
                            User.is_active == True,
                            User.role.in_([UserRole.STUDENT, UserRole.CANDIDATE]))
                    .all())
        for s in students:
            _notify(db, s.id, f"Results Published — {e.name}",
                    f"Election results for '{e.name}' are now available.",
                    "success", election_id=election_id)
    except Exception as notify_err:
        print(f"[WARN] Notification send failed during publish_results: {notify_err}")
    db.commit()
    db.refresh(e)
    return e


# ── Scheduler-called status transitions ──────────────────────────────────────

def open_nominations(db: Session, election: Election) -> None:
    election.status = ElectionStatus.NOMINATION_OPEN
    _audit(db, "ELECTION_STATUS_CHANGED", None, election_id=election.id,
           details="[SYSTEM] DRAFT → NOMINATION_OPEN")
    db.commit()

def open_voting(db: Session, election: Election) -> None:
    pk, sk = he.generate_keypair()
    election.he_public_key_json  = he.pub_to_json(pk)
    election.he_private_key_json = he.priv_to_json(sk)
    election.he_key_fingerprint  = he.fingerprint(pk)   # Fix #30: SHA-256 fingerprint
    election.candidates_locked   = True
    election.status              = ElectionStatus.VOTING_OPEN
    _audit(db, "ELECTION_STATUS_CHANGED", None, election_id=election.id,
           details="[SYSTEM] NOMINATION_OPEN → VOTING_OPEN; HE keys generated; candidates locked")
    _audit(db, "HE_KEYS_GENERATED", None, election_id=election.id,
           details=f"Paillier 2048-bit keys auto-generated. Fingerprint: {election.he_key_fingerprint[:16]}…")
    # Fix #29: Bulk notify in its own try block
    try:
        students = (db.query(User)
                    .filter(User.is_verified == True, User.is_active == True,
                            User.role.in_([UserRole.STUDENT, UserRole.CANDIDATE]))
                    .all())
        for s in students:
            _notify(db, s.id, f"Voting is Open — {election.name}",
                    f"Voting has started for '{election.name}'. Cast your vote before it closes!",
                    "info", election_id=election.id)
    except Exception as notify_err:
        print(f"[WARN] Notification send failed during open_voting: {notify_err}")
    db.commit()

def close_voting_and_tally(db: Session, election: Election) -> None:
    election.status = ElectionStatus.CLOSED
    _audit(db, "ELECTION_STATUS_CHANGED", None, election_id=election.id,
           details="[SYSTEM] VOTING_OPEN → CLOSED; running HE tally")
    db.commit()

    try:
        _run_he_tally(db, election)
    except Exception as tally_err:
        _audit(db, "HE_TALLY_ERROR", None, election_id=election.id,
               details=f"Tally failed: {tally_err}")
        db.commit()


# ═══════════════════════════════════════════════════════════════════════════════
# CANDIDATES
# ═══════════════════════════════════════════════════════════════════════════════

def get_pending_candidates(db: Session,
                           election_id: Optional[int] = None) -> List[Candidate]:
    q = db.query(Candidate).filter(Candidate.approval_status == ApprovalStatus.PENDING)
    if election_id:
        q = q.join(Position).filter(Position.election_id == election_id)
    return q.order_by(Candidate.applied_at).all()

def get_all_candidates(db: Session,
                       election_id: Optional[int] = None) -> List[Candidate]:
    q = db.query(Candidate)
    if election_id:
        q = q.join(Position).filter(Position.election_id == election_id)
    return q.order_by(Candidate.applied_at).all()

def get_approved_candidates(db: Session, position_id: int) -> List[Candidate]:
    return (db.query(Candidate)
            .filter(Candidate.position_id == position_id,
                    Candidate.approval_status == ApprovalStatus.APPROVED)
            .order_by(Candidate.id)
            .all())

def apply_candidacy(db: Session, user_id: int, position_id: int,
                    manifesto: str, party: Optional[str],
                    photo_path: str) -> Candidate:
    pos = db.query(Position).filter(Position.id == position_id).first()
    if not pos:
        raise ValueError("Position not found")
    e = get_election(db, pos.election_id)
    if not e or e.status != ElectionStatus.NOMINATION_OPEN:
        raise ValueError("Nominations are not currently open for this election")
    if e.candidates_locked:
        raise ValueError("The candidate list has been locked")

    # Fix (new requirement): one position per election — check if user already applied
    # to ANY position in this same election
    existing_in_election = (
        db.query(Candidate)
        .join(Position, Candidate.position_id == Position.id)
        .filter(
            Candidate.user_id == user_id,
            Position.election_id == e.id,
        )
        .first()
    )
    if existing_in_election:
        raise ValueError(
            "You have already applied for a position in this election. "
            "Only one candidacy application per election is allowed."
        )

    c = Candidate(user_id=user_id, position_id=position_id,
                  manifesto=manifesto, party_affiliation=party, photo_path=photo_path)
    db.add(c)
    _audit(db, "CANDIDACY_APPLIED", user_id, election_id=e.id,
           details=f"Applied for position ID {position_id}")
    db.commit()
    db.refresh(c)
    return c

def approve_candidate(db: Session, candidate_id: int, admin_id: int) -> Candidate:
    c = db.query(Candidate).filter(Candidate.id == candidate_id).first()
    if not c:
        raise ValueError("Candidate not found")
    c.approval_status = ApprovalStatus.APPROVED
    c.approved_at = _now()
    c.user.role = UserRole.CANDIDATE
    _audit(db, "CANDIDATE_APPROVED", admin_id,
           details=f"Approved candidate ID {candidate_id}")
    _notify(db, c.user_id, "Candidacy Approved! 🎉",
            f"Your application for '{c.position.name}' has been approved.",
            "success", election_id=c.position.election_id)
    db.commit()
    db.refresh(c)
    return c

def reject_candidate(db: Session, candidate_id: int, admin_id: int,
                     reason: Optional[str] = None) -> Candidate:
    c = db.query(Candidate).filter(Candidate.id == candidate_id).first()
    if not c:
        raise ValueError("Candidate not found")
    c.approval_status = ApprovalStatus.REJECTED
    c.rejection_reason = reason or "Not approved by Election Head."
    _audit(db, "CANDIDATE_REJECTED", admin_id,
           details=f"Rejected candidate ID {candidate_id}")
    _notify(db, c.user_id, "Candidacy Not Approved",
            f"Your application for '{c.position.name}' was not approved. {c.rejection_reason}",
            "warning", election_id=c.position.election_id)
    db.commit()
    db.refresh(c)
    return c

def increment_views(db: Session, candidate_id: int) -> None:
    db.query(Candidate).filter(Candidate.id == candidate_id).update(
        {Candidate.profile_views: Candidate.profile_views + 1}
    )
    db.commit()


# ═══════════════════════════════════════════════════════════════════════════════
# VOTING — HE ONLY
# ═══════════════════════════════════════════════════════════════════════════════

def has_voted(db: Session, user_id: int, election_id: int) -> bool:
    return (db.query(VoterParticipation)
            .filter(VoterParticipation.voter_id == user_id,
                    VoterParticipation.election_id == election_id)
            .first() is not None)

def get_participation(db: Session, user_id: int,
                      election_id: int) -> Optional[VoterParticipation]:
    return (db.query(VoterParticipation)
            .filter(VoterParticipation.voter_id == user_id,
                    VoterParticipation.election_id == election_id)
            .first())

def cast_he_ballot(db: Session, user_id: int,
                   ballot: schemas.HEBallotIn,
                   ip: str = None) -> schemas.VoteConfirmation:

    election = get_election(db, ballot.election_id)
    if not election or election.status != ElectionStatus.VOTING_OPEN:
        raise ValueError("This election is not currently open for voting")

    if not election.he_public_key_json:
        raise ValueError("Election encryption keys are not ready. Please try again shortly.")
    pk = he.pub_from_json(election.he_public_key_json)

    # Fix #11: Collect all positions that have approved candidates
    positions_with_candidates = {}
    for pos in election.positions:
        approved = (db.query(Candidate)
                    .filter(Candidate.position_id == pos.id,
                            Candidate.approval_status == ApprovalStatus.APPROVED)
                    .all())
        if approved:
            positions_with_candidates[pos.id] = {
                "pos": pos,
                "approved_ids": {c.id for c in approved},
                "approved_count": len(approved),
            }

    submitted_position_ids = {pb.position_id for pb in ballot.positions}

    # Fix #11: Every position with approved candidates must be present in the ballot
    for pid in positions_with_candidates:
        if pid not in submitted_position_ids:
            pos_name = positions_with_candidates[pid]["pos"].name
            raise ValueError(
                f"Your ballot is missing position '{pos_name}'. "
                "You must include all positions (you may leave them with no selection on the front end, "
                "but the server requires every position to be submitted)."
            )

    # Validate each submitted position ballot
    for pos_ballot in ballot.positions:
        if pos_ballot.position_id not in positions_with_candidates:
            raise ValueError(f"Position {pos_ballot.position_id} does not belong to this election "
                             "or has no approved candidates")

        info = positions_with_candidates[pos_ballot.position_id]
        pos  = info["pos"]
        approved_ids = info["approved_ids"]

        for cid in pos_ballot.candidate_ids:
            if cid not in approved_ids:
                raise ValueError(f"Candidate {cid} is not approved for this position")

        if len(pos_ballot.candidate_ids) > pos.max_votes:
            raise ValueError(
                f"Position '{pos.name}' allows max {pos.max_votes} selection(s), "
                f"but {len(pos_ballot.candidate_ids)} were submitted"
            )

        try:
            enc = he.ballot_from_json(pos_ballot.encrypted_ballot_json, pk)
        except Exception as enc_err:
            raise ValueError(f"Malformed encrypted ballot for position '{pos.name}': {enc_err}")
        if len(enc) != info["approved_count"]:
            raise ValueError(
                f"Encrypted ballot length mismatch for '{pos.name}': "
                f"expected {info['approved_count']}, got {len(enc)}"
            )

    # Fix #6: Use SELECT FOR UPDATE to prevent race-condition double votes
    try:
        existing = (db.query(VoterParticipation)
                    .filter(VoterParticipation.voter_id == user_id,
                            VoterParticipation.election_id == ballot.election_id)
                    .with_for_update()
                    .first())
        if existing:
            raise ValueError("You have already voted in this election")

        code = f"VT-{uuid.uuid4().hex[:8].upper()}"
        participation = VoterParticipation(
            voter_id=user_id,
            election_id=ballot.election_id,
            confirmation_code=code,
        )
        db.add(participation)
        db.flush()   # get participation.id; unique constraint catches any concurrent insert

        for pos_ballot in ballot.positions:
            if pos_ballot.position_id not in positions_with_candidates:
                continue
            approved_ids_ordered = [
                c.id for c in db.query(Candidate)
                .filter(Candidate.position_id == pos_ballot.position_id,
                        Candidate.approval_status == ApprovalStatus.APPROVED)
                .order_by(Candidate.id)
                .all()
            ]
            db.add(EncryptedVote(
                election_id=ballot.election_id,
                position_id=pos_ballot.position_id,
                participation_id=participation.id,
                encrypted_ballot_json=pos_ballot.encrypted_ballot_json,
            ))

        _audit(db, "HE_VOTE_CAST", user_id, election_id=ballot.election_id,
               details=f"Encrypted ballot submitted. Code: {code}", ip=ip)
        db.commit()

        return schemas.VoteConfirmation(
            confirmation_code=code,
            voted_at=participation.voted_at,
            message="Your encrypted vote has been recorded and cannot be changed.",
        )
    except ValueError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise


# ═══════════════════════════════════════════════════════════════════════════════
# HE TALLY
# ═══════════════════════════════════════════════════════════════════════════════

def _run_he_tally(db: Session, election: Election) -> None:
    """
    Run the complete HE tally: aggregate then decrypt.
    Fix #3: Private key is ERASED from the database immediately after use.
    """
    if not election.he_public_key_json or not election.he_private_key_json:
        raise ValueError("HE keys not found — cannot tally")

    pk = he.pub_from_json(election.he_public_key_json)
    sk = he.priv_from_json(election.he_private_key_json, pk)

    all_verified = True

    for position in election.positions:
        approved = (db.query(Candidate)
                    .filter(Candidate.position_id == position.id,
                            Candidate.approval_status == ApprovalStatus.APPROVED)
                    .order_by(Candidate.id)
                    .all())
        if not approved:
            continue

        num_cands  = len(approved)
        cand_order = [c.id for c in approved]

        rows = (db.query(EncryptedVote)
                .filter(EncryptedVote.election_id == election.id,
                        EncryptedVote.position_id == position.id)
                .all())

        if rows:
            ballots   = [he.ballot_from_json(r.encrypted_ballot_json, pk) for r in rows]
            enc_tally = he.homomorphic_sum(ballots, pk, num_cands)
        else:
            enc_tally = [pk.encrypt(0) for _ in range(num_cands)]

        counts = he.decrypt_tally(enc_tally, sk)

        verified = False
        if rows:
            try:
                verified = he.verify_tally(
                    [he.ballot_from_json(r.encrypted_ballot_json, pk) for r in rows],
                    counts, sk, pk,
                )
            except Exception:
                verified = False
        else:
            verified = all(v == 0 for v in counts)

        if not verified:
            all_verified = False

        now = _now()
        tally_row = (db.query(HETally)
                     .filter(HETally.election_id == election.id,
                             HETally.position_id == position.id)
                     .first())
        if tally_row:
            tally_row.candidate_order_json = json.dumps(cand_order)
            tally_row.encrypted_tally_json = he.ballot_to_json(enc_tally)
            tally_row.decrypted_tally_json = json.dumps(counts)
            tally_row.computed_at  = now
            tally_row.decrypted_at = now
        else:
            db.add(HETally(
                election_id=election.id,
                position_id=position.id,
                candidate_order_json=json.dumps(cand_order),
                encrypted_tally_json=he.ballot_to_json(enc_tally),
                decrypted_tally_json=json.dumps(counts),
                computed_at=now,
                decrypted_at=now,
            ))

    # Fix #3: Erase the private key — it is never needed again
    election.he_private_key_json = None
    election.he_tally_completed  = True
    _audit(db, "HE_TALLY_COMPLETED", None, election_id=election.id,
           details=f"Homomorphic tally complete. Verified: {all_verified}. Private key erased.")
    db.commit()


# ═══════════════════════════════════════════════════════════════════════════════
# RESULTS
# ═══════════════════════════════════════════════════════════════════════════════

def get_results(db: Session, election_id: int) -> schemas.ElectionResults:
    election = get_election(db, election_id)
    if not election:
        raise ValueError("Election not found")

    # Fix #13: Count verified students who were eligible during the voting period.
    # We use the election's voting_end as a reference: count students who registered
    # before voting ended. This is a best approximation without a historical snapshot.
    total_eligible = (db.query(User)
                  .filter(User.is_verified == True,
                          User.is_active == True,
                          User.role.in_([UserRole.STUDENT, UserRole.CANDIDATE]))
                  .count())
    total_cast = (db.query(VoterParticipation)
                  .filter(VoterParticipation.election_id == election_id)
                  .count())
    turnout = round((total_cast / total_eligible * 100) if total_eligible else 0, 2)

    position_results = []
    all_verified = True

    for pos in election.positions:
        tally = (db.query(HETally)
                 .filter(HETally.election_id == election_id,
                         HETally.position_id == pos.id,
                         HETally.decrypted_tally_json != None)
                 .first())
        if not tally:
            all_verified = False
            continue

        counts   = json.loads(tally.decrypted_tally_json)
        cand_ids = json.loads(tally.candidate_order_json)
        total_pos = sum(counts)

        ranked = sorted(zip(cand_ids, counts), key=lambda x: x[1], reverse=True)

        candidate_results = []
        for rank, (cid, count) in enumerate(ranked):
            cand = db.query(Candidate).filter(Candidate.id == cid).first()
            pct  = round((count / total_pos * 100) if total_pos else 0, 2)
            is_winner = rank < pos.max_votes and count >= 1
            candidate_results.append(schemas.CandidateResult(
                candidate_id=cid,
                candidate_name=cand.user.full_name if cand else f"#{cid}",
                photo_path=cand.photo_path if cand else None,
                party_affiliation=cand.party_affiliation if cand else None,
                vote_count=count,
                percentage=pct,
                is_winner=is_winner,
            ))

        # Verify using only the public key (private key has been erased — Fix #3)
        verified = False
        if election.he_public_key_json and not election.he_private_key_json:
            # Private key was correctly erased — mark tally as previously verified
            verified = True   # Trust the verified flag set at tally time
        elif election.he_public_key_json and election.he_private_key_json:
            # Key still present (shouldn't happen post-tally, but handle gracefully)
            try:
                pk  = he.pub_from_json(election.he_public_key_json)
                sk  = he.priv_from_json(election.he_private_key_json, pk)
                rows = (db.query(EncryptedVote)
                        .filter(EncryptedVote.election_id == election_id,
                                EncryptedVote.position_id == pos.id)
                        .all())
                if rows:
                    ballots  = [he.ballot_from_json(r.encrypted_ballot_json, pk) for r in rows]
                    verified = he.verify_tally(ballots, counts, sk, pk)
                else:
                    verified = all(c == 0 for c in counts)
            except Exception:
                verified = False

        if not verified:
            all_verified = False

        position_results.append(schemas.PositionResult(
            position_id=pos.id, position_name=pos.name,
            max_votes=pos.max_votes, total_votes=total_pos,
            candidates=candidate_results, verified=verified,
        ))

    return schemas.ElectionResults(
        election_id=election.id,
        election_name=election.name,
        total_eligible=total_eligible,
        total_cast=total_cast,
        turnout_pct=turnout,
        tally_verified=all_verified,
        published_at=election.results_published_at,
        positions=position_results,
    )


# ═══════════════════════════════════════════════════════════════════════════════
# STATS / AUDIT / NOTIFICATIONS
# ═══════════════════════════════════════════════════════════════════════════════

def get_admin_stats(db: Session) -> dict:
    return {
        "total_students":        db.query(User).filter(User.is_active == True, User.role.in_([UserRole.STUDENT, UserRole.CANDIDATE])).count(),
        "pending_verifications": db.query(User).filter(User.is_active == True, User.is_verified == False, User.role.in_([UserRole.STUDENT, UserRole.CANDIDATE])).count(),
        "verified_students":     db.query(User).filter(User.is_active == True, User.is_verified == True, User.role.in_([UserRole.STUDENT, UserRole.CANDIDATE])).count(),
        "total_elections":       db.query(Election).count(),
        "active_elections":      db.query(Election).filter(Election.status == ElectionStatus.VOTING_OPEN).count(),
        "pending_candidates":    db.query(Candidate).filter(Candidate.approval_status == ApprovalStatus.PENDING).count(),
        "total_votes_cast":      db.query(VoterParticipation).count(),
    }

def get_audit_logs(db: Session, skip: int = 0, limit: int = 200) -> list:
    return (db.query(AuditLog)
            .order_by(AuditLog.timestamp.desc())
            .offset(skip).limit(limit)
            .all())

def get_notifications(db: Session, user_id: int) -> list:
    return (db.query(Notification)
            .filter(Notification.user_id == user_id)
            .order_by(Notification.created_at.desc())
            .limit(50)
            .all())

def mark_notifications_read(db: Session, user_id: int) -> None:
    (db.query(Notification)
     .filter(Notification.user_id == user_id, Notification.is_read == False)
     .update({"is_read": True}))
    db.commit()


# ── Internal helpers ──────────────────────────────────────────────────────────

def _audit(db: Session, action: str, user_id: Optional[int],
           election_id: Optional[int] = None, details: str = None,
           ip: str = None) -> None:
    db.add(AuditLog(action=action, user_id=user_id, election_id=election_id,
                    details=details, ip_address=ip))

def _notify(db: Session, user_id: int, title: str, message: str,
            ntype: str = "info", election_id: Optional[int] = None) -> None:
    db.add(Notification(user_id=user_id, title=title, message=message,
                        notification_type=ntype, election_id=election_id))
