from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Form, Request
from sqlalchemy.orm import Session
from typing import List
import shutil, os
from pathlib import Path

from ..database import get_db
from ..auth import get_current_verified_user, get_current_user
from ..models import User, ElectionStatus, Candidate, ApprovalStatus
from .. import schemas, crud

router = APIRouter(prefix="/api", tags=["Voting"])

_BASE_DIR = Path(__file__).resolve().parent.parent.parent.parent
UPLOAD_DIR_PHOTOS = _BASE_DIR / "uploads" / "candidate_photos"
UPLOAD_DIR_PHOTOS.mkdir(parents=True, exist_ok=True)

# ---------- Elections ----------
@router.get("/elections", response_model=List[schemas.ElectionResponse])
async def get_elections(db: Session = Depends(get_db), current_user: User = Depends(get_current_verified_user)):
    return crud.get_elections(db)

@router.get("/elections/active", response_model=List[schemas.ElectionResponse])
async def get_active_elections(db: Session = Depends(get_db), current_user: User = Depends(get_current_verified_user)):
    return crud.get_active_elections(db)

@router.get("/elections/{election_id}", response_model=schemas.ElectionResponse)
async def get_election(election_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_verified_user)):
    e = crud.get_election(db, election_id)
    if not e:
        raise HTTPException(status_code=404, detail="Election not found")
    return e

# ---------- Candidates ----------
@router.get("/positions/{position_id}/candidates", response_model=List[schemas.CandidateResponse])
async def get_candidates_for_position(position_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_verified_user)):
    return crud.get_approved_candidates(db, position_id)

@router.post("/candidates/apply", response_model=schemas.CandidateResponse)
async def apply_for_candidacy(
    position_id: int = Form(...), manifesto: str = Form(...), party_affiliation: str = Form(None),
    photo: UploadFile = File(...), db: Session = Depends(get_db), current_user: User = Depends(get_current_verified_user)
):
    ext = os.path.splitext(photo.filename)[1].lower()
    file_path = UPLOAD_DIR_PHOTOS / f"candidate_{current_user.id}_{position_id}{ext}"
    with file_path.open("wb") as buf:
        shutil.copyfileobj(photo.file, buf)
    relative_path = f"uploads/candidate_photos/candidate_{current_user.id}_{position_id}{ext}"
    candidate_data = schemas.CandidateCreate(position_id=position_id, manifesto=manifesto, party_affiliation=party_affiliation)
    try:
        return crud.create_candidate_application(db, current_user.id, candidate_data, relative_path)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/my-candidacy", response_model=List[schemas.CandidateResponse])
async def get_my_candidacy(db: Session = Depends(get_db), current_user: User = Depends(get_current_verified_user)):
    return db.query(Candidate).filter(Candidate.user_id == current_user.id).all()

@router.get("/candidates/{candidate_id}", response_model=schemas.CandidateResponse)
async def get_candidate(candidate_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_verified_user)):
    crud.increment_profile_views(db, candidate_id)
    c = db.query(Candidate).filter(Candidate.id == candidate_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Candidate not found")
    return c

# ---------- Voting ----------
@router.post("/vote", response_model=schemas.VoteConfirmation)
async def cast_vote(ballot: schemas.BallotSubmit, request: Request, db: Session = Depends(get_db), current_user: User = Depends(get_current_verified_user)):
    from .models import UserRole
    if current_user.role == UserRole.ELECTION_HEAD:
        raise HTTPException(status_code=403, detail="Election administrators cannot vote")
    try:
        return crud.cast_ballot(db, current_user.id, ballot, request.client.host)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/elections/{election_id}/has-voted")
async def check_voted(election_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_verified_user)):
    has_voted = crud.has_user_voted(db, current_user.id, election_id)
    participation = crud.get_participation(db, current_user.id, election_id) if has_voted else None
    return {"has_voted": has_voted, "confirmation_code": participation.confirmation_code if participation else None, "voted_at": participation.voted_at if participation else None}

# ---------- Results ----------
@router.get("/elections/{election_id}/results", response_model=schemas.ElectionResults)
async def get_results(election_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_verified_user)):
    election = crud.get_election(db, election_id)
    if not election:
        raise HTTPException(status_code=404, detail="Election not found")
    if election.status != ElectionStatus.RESULTS_PUBLISHED:
        raise HTTPException(status_code=403, detail="Results not yet published")
    return crud.get_election_results(db, election_id)
