from fastapi import APIRouter, Depends, HTTPException, status, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from typing import List, Optional
import csv, io

from ..database import get_db
from ..auth import get_current_admin
from ..models import Candidate, User, ElectionStatus, UserRole
from .. import schemas, crud

router = APIRouter(prefix="/api/admin", tags=["Admin"])

# ---------- Stats ----------
@router.get("/stats")
async def get_stats(db: Session = Depends(get_db), admin: User = Depends(get_current_admin)):
    return crud.get_admin_stats(db)

# ---------- Student Management ----------
@router.get("/students/pending", response_model=List[schemas.UserResponse])
async def get_pending_students(db: Session = Depends(get_db), admin: User = Depends(get_current_admin)):
    return crud.get_pending_students(db)

@router.get("/students/all", response_model=List[schemas.UserResponse])
async def get_all_students(db: Session = Depends(get_db), admin: User = Depends(get_current_admin)):
    return crud.get_all_students(db)

@router.post("/students/{user_id}/verify")
async def verify_student(user_id: int, request: Request, db: Session = Depends(get_db), admin: User = Depends(get_current_admin)):
    user = crud.verify_student(db, user_id, admin.id, request.client.host)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return {"message": "Student verified successfully"}

@router.post("/students/{user_id}/reject")
async def reject_student(user_id: int, body: schemas.RejectRequest, request: Request, db: Session = Depends(get_db), admin: User = Depends(get_current_admin)):
    success = crud.reject_student(db, user_id, admin.id, body.reason, request.client.host)
    if not success:
        raise HTTPException(status_code=404, detail="User not found")
    return {"message": "Student rejected"}

# ---------- Candidate Management ----------
@router.get("/candidates/pending", response_model=List[schemas.CandidateResponse])
async def get_pending_candidates(election_id: int = None, db: Session = Depends(get_db), admin: User = Depends(get_current_admin)):
    return crud.get_pending_candidates(db, election_id)

@router.get("/candidates/all", response_model=List[schemas.CandidateResponse])
async def get_all_candidates(election_id: int = None, db: Session = Depends(get_db), admin: User = Depends(get_current_admin)):
    return crud.get_all_candidates(db, election_id)

@router.post("/candidates/{candidate_id}/approve")
async def approve_candidate(candidate_id: int, request: Request, db: Session = Depends(get_db), admin: User = Depends(get_current_admin)):
    c = crud.approve_candidate(db, candidate_id, admin.id)
    if not c:
        raise HTTPException(status_code=404, detail="Candidate not found")
    return {"message": "Candidate approved"}

@router.post("/candidates/{candidate_id}/reject")
async def reject_candidate(candidate_id: int, body: schemas.RejectRequest, db: Session = Depends(get_db), admin: User = Depends(get_current_admin)):
    c = crud.reject_candidate(db, candidate_id, admin.id, body.reason)
    if not c:
        raise HTTPException(status_code=404, detail="Candidate not found")
    return {"message": "Candidate rejected"}

# ---------- Election Management ----------
@router.get("/elections", response_model=List[schemas.ElectionResponse])
async def get_all_elections(db: Session = Depends(get_db), admin: User = Depends(get_current_admin)):
    return crud.get_elections(db)

@router.post("/elections", response_model=schemas.ElectionResponse)
async def create_election(election: schemas.ElectionCreate, db: Session = Depends(get_db), admin: User = Depends(get_current_admin)):
    return crud.create_election(db, election, admin.id)

@router.put("/elections/{election_id}/status")
async def update_status(election_id: int, body: schemas.ElectionStatusUpdate, request: Request, db: Session = Depends(get_db), admin: User = Depends(get_current_admin)):
    election = crud.get_election(db, election_id)
    if not election:
        raise HTTPException(status_code=404, detail="Election not found")
    try:
        election = crud.update_election_status(db, election_id, body.status, admin.id, request.client.host)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"message": f"Election status updated to {body.status}"}

@router.post("/elections/{election_id}/lock-candidates")
async def lock_candidates(election_id: int, db: Session = Depends(get_db), admin: User = Depends(get_current_admin)):
    election = crud.lock_candidates(db, election_id, admin.id)
    if not election:
        raise HTTPException(status_code=404, detail="Election not found")
    return {"message": "Candidates locked"}

@router.post("/elections/{election_id}/publish-results")
async def publish_results(election_id: int, request: Request, db: Session = Depends(get_db), admin: User = Depends(get_current_admin)):
    election = crud.get_election(db, election_id)
    if not election:
        raise HTTPException(status_code=404, detail="Election not found")
    if election.status != ElectionStatus.CLOSED:
        raise HTTPException(status_code=400, detail="Election must be closed before publishing results")
    crud.update_election_status(db, election_id, ElectionStatus.RESULTS_PUBLISHED, admin.id, request.client.host)
    return {"message": "Results published"}

@router.get("/elections/{election_id}/results", response_model=schemas.ElectionResults)
async def get_admin_results(election_id: int, db: Session = Depends(get_db), admin: User = Depends(get_current_admin)):
    election = crud.get_election(db, election_id)
    if not election:
        raise HTTPException(status_code=404, detail="Election not found")
    if election.status not in [ElectionStatus.CLOSED, ElectionStatus.RESULTS_PUBLISHED]:
        raise HTTPException(status_code=400, detail="Election must be closed to view results")
    return crud.get_election_results(db, election_id)

# ---------- Audit ----------
@router.get("/audit-logs")
async def get_audit_logs(skip: int = 0, limit: int = 100, db: Session = Depends(get_db), admin: User = Depends(get_current_admin)):
    return crud.get_audit_logs(db, skip, limit)

@router.get("/elections/{election_id}/audit-logs")
async def get_election_audit_logs(election_id: int, db: Session = Depends(get_db), admin: User = Depends(get_current_admin)):
    return crud.get_election_audit_logs(db, election_id)

@router.get("/audit-logs/export")
async def export_audit_csv(db: Session = Depends(get_db), admin: User = Depends(get_current_admin)):
    logs = crud.get_audit_logs(db, 0, 10000)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID", "Action", "User ID", "Election ID", "Details", "IP Address", "Timestamp"])
    for log in logs:
        writer.writerow([log.id, log.action, log.user_id, log.election_id, log.details, log.ip_address, log.timestamp])
    output.seek(0)
    return StreamingResponse(iter([output.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=audit_logs.csv"})
