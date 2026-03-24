from __future__ import annotations
import csv
import io
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from ..auth import require_admin
from ..database import get_db
from ..models import User
from .. import crud, schemas

router = APIRouter(prefix="/api/admin", tags=["Admin"])


# ── Stats ─────────────────────────────────────────────────────────────────────

@router.get("/stats")
async def stats(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    return crud.get_admin_stats(db)


# ── Students ──────────────────────────────────────────────────────────────────

@router.get("/students/pending", response_model=List[schemas.UserOut])
async def pending_students(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    return crud.get_pending_students(db)

@router.get("/students/all", response_model=List[schemas.UserOut])
async def all_students(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    return crud.get_all_students(db)

@router.post("/students/{user_id}/verify")
async def verify_student(
    user_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    user = crud.verify_student(db, user_id, admin.id, request.client.host)
    if not user:
        raise HTTPException(404, detail="Student not found")
    return {"message": "Student verified successfully"}

@router.post("/students/{user_id}/reject")
async def reject_student(
    user_id: int,
    body: schemas.RejectReasonIn,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    ok = crud.reject_student(db, user_id, admin.id, body.reason, request.client.host)
    if not ok:
        raise HTTPException(404, detail="Student not found")
    return {"message": "Student rejected. They may re-register with corrected information."}


# ── Elections ─────────────────────────────────────────────────────────────────

@router.get("/elections", response_model=List[schemas.ElectionOut])
async def get_elections(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    return crud.get_all_elections(db)

@router.post("/elections", response_model=schemas.ElectionOut, status_code=201)
async def create_election(
    data: schemas.ElectionIn,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    return crud.create_election(db, data, admin.id)

@router.post("/elections/{election_id}/lock-candidates",
             response_model=schemas.ElectionOut)
async def lock_candidates(
    election_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    try:
        return crud.lock_candidates(db, election_id, admin.id)
    except ValueError as err:
        raise HTTPException(400, detail=str(err))

@router.post("/elections/{election_id}/publish-results",
             response_model=schemas.ElectionOut)
async def publish_results(
    election_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    try:
        return crud.publish_results(db, election_id, admin.id, request.client.host)
    except ValueError as err:
        raise HTTPException(400, detail=str(err))

@router.get("/elections/{election_id}/results",
            response_model=schemas.ElectionResults)
async def admin_results(
    election_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    from ..models import ElectionStatus
    # Fix #14: use a distinct name so it doesn't shadow the election object
    election_obj = crud.get_election(db, election_id)
    if not election_obj:
        raise HTTPException(404, detail="Election not found")
    if election_obj.status not in (ElectionStatus.CLOSED, ElectionStatus.RESULTS_PUBLISHED):
        raise HTTPException(400, detail="Results are only available after the election closes")
    if not election_obj.he_tally_completed:
        raise HTTPException(400, detail="Homomorphic tally is not yet complete")
    try:
        return crud.get_results(db, election_id)
    except ValueError as err:           # Fix #14: use 'err' not 'e' to avoid shadowing
        raise HTTPException(400, detail=str(err))


# ── Candidates ────────────────────────────────────────────────────────────────

@router.get("/candidates/pending", response_model=List[schemas.CandidateOut])
async def pending_candidates(
    election_id: Optional[int] = None,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    return crud.get_pending_candidates(db, election_id)

@router.get("/candidates/all", response_model=List[schemas.CandidateOut])
async def all_candidates(
    election_id: Optional[int] = None,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    return crud.get_all_candidates(db, election_id)

@router.post("/candidates/{candidate_id}/approve",
             response_model=schemas.CandidateOut)
async def approve_candidate(
    candidate_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    try:
        return crud.approve_candidate(db, candidate_id, admin.id)
    except ValueError as err:
        raise HTTPException(400, detail=str(err))

@router.post("/candidates/{candidate_id}/reject",
             response_model=schemas.CandidateOut)
async def reject_candidate(
    candidate_id: int,
    body: schemas.RejectReasonIn,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    try:
        return crud.reject_candidate(db, candidate_id, admin.id, body.reason)
    except ValueError as err:
        raise HTTPException(400, detail=str(err))


# ── Audit ─────────────────────────────────────────────────────────────────────

@router.get("/audit-logs")
async def audit_logs(
    skip: int = 0,
    limit: int = 200,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    return crud.get_audit_logs(db, skip, limit)

@router.get("/audit-logs/export")
async def export_audit(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    logs = crud.get_audit_logs(db, 0, 10000)
    buf  = io.StringIO()
    w    = csv.writer(buf)
    w.writerow(["ID", "Timestamp", "Action", "User ID", "Election ID", "IP"])
    for log in logs:
        # Fix #28: Details column excluded from CSV export to prevent PII leakage
        w.writerow([log.id, log.timestamp, log.action, log.user_id,
                    log.election_id, log.ip_address])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=audit_logs.csv"},
    )
