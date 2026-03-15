from datetime import datetime
from sqlalchemy.orm import Session
from .database import SessionLocal
from .models import Election, ElectionStatus, AuditLog

def update_election_statuses():
    db: Session = SessionLocal()
    try:
        now = datetime.utcnow()
        elections = db.query(Election).filter(
            Election.status.in_([ElectionStatus.DRAFT, ElectionStatus.NOMINATION_OPEN, ElectionStatus.VOTING_OPEN])
        ).all()
        for election in elections:
            old = election.status
            new_status = None
            if election.status == ElectionStatus.DRAFT and election.nomination_start <= now:
                new_status = ElectionStatus.NOMINATION_OPEN
            elif election.status == ElectionStatus.NOMINATION_OPEN and election.voting_start <= now:
                new_status = ElectionStatus.VOTING_OPEN
            elif election.status == ElectionStatus.VOTING_OPEN and election.voting_end <= now:
                new_status = ElectionStatus.CLOSED
            if new_status:
                election.status = new_status
                log = AuditLog(
                    action="ELECTION_STATUS_CHANGED",
                    user_id=None,
                    election_id=election.id,
                    details=f"[SYSTEM] Auto-transition from {old} to {new_status}"
                )
                db.add(log)
                # Notify students when voting opens
                if new_status == ElectionStatus.VOTING_OPEN:
                    from .models import User, UserRole, Notification
                    students = db.query(User).filter(
                        User.is_verified == True,
                        User.is_active == True,
                        User.role.in_([UserRole.STUDENT, UserRole.CANDIDATE])
                    ).all()
                    for s in students:
                        db.add(Notification(
                            user_id=s.id,
                            title="Voting Has Started!",
                            message=f"Voting is now open for '{election.name}'. Cast your vote before it closes.",
                            notification_type="info"
                        ))
        db.commit()
    except Exception as e:
        db.rollback()
        print(f"Scheduler error: {e}")
    finally:
        db.close()
