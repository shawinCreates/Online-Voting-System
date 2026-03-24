from __future__ import annotations
import io
import re
from pathlib import Path
from typing import List

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy.orm import Session

from ..auth import require_verified
from ..database import get_db
from ..models import Candidate, ElectionStatus, User, UserRole
from .. import crud, schemas

router = APIRouter(prefix="/api", tags=["Voting"])

_BASE_DIR  = Path(__file__).resolve().parents[4]
_PHOTO_DIR = _BASE_DIR / "uploads" / "candidate_photos"
_PHOTO_DIR.mkdir(parents=True, exist_ok=True)

# Fix #4/#5: Allowed MIME types and size cap for candidate photos
_ALLOWED_PHOTO_TYPES = {"image/jpeg", "image/png", "image/jpg"}
_MAX_PHOTO_BYTES     = 5 * 1024 * 1024   # 5 MB

# Extension map derived from content-type (never trust the filename extension)
_EXT_MAP = {
    "image/jpeg": ".jpg",
    "image/jpg":  ".jpg",
    "image/png":  ".png",
}


# ── Elections ─────────────────────────────────────────────────────────────────

@router.get("/elections", response_model=List[schemas.ElectionOut])
async def get_elections(
    db: Session = Depends(get_db),
    user: User = Depends(require_verified),
):
    return crud.get_all_elections(db)

@router.get("/elections/{election_id}", response_model=schemas.ElectionOut)
async def get_election(
    election_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_verified),
):
    e = crud.get_election(db, election_id)
    if not e:
        raise HTTPException(404, detail="Election not found")
    return e

@router.get("/elections/{election_id}/he-public-key",
            response_model=schemas.HEPublicKeyOut)
async def he_public_key(
    election_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_verified),
):
    e = crud.get_election(db, election_id)
    if not e or not e.he_public_key_json:
        raise HTTPException(404, detail="Encryption keys are not yet available for this election")
    return schemas.HEPublicKeyOut(
        election_id=election_id,
        public_key_json=e.he_public_key_json,
        fingerprint=e.he_key_fingerprint or "",
    )


# ── Candidates ────────────────────────────────────────────────────────────────

@router.get("/positions/{position_id}/candidates",
            response_model=List[schemas.CandidateOut])
async def candidates_for_position(
    position_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_verified),
):
    return crud.get_approved_candidates(db, position_id)

@router.get("/candidates/{candidate_id}", response_model=schemas.CandidateOut)
async def get_candidate(
    candidate_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_verified),
):
    c = db.query(Candidate).filter(Candidate.id == candidate_id).first()
    if not c:
        raise HTTPException(404, detail="Candidate not found")
    crud.increment_views(db, candidate_id)
    return c

@router.get("/my-candidacy", response_model=List[schemas.CandidateOut])
async def my_candidacy(
    db: Session = Depends(get_db),
    user: User = Depends(require_verified),
):
    return (
        db.query(Candidate)
        .filter(Candidate.user_id == user.id)
        .order_by(Candidate.applied_at.desc())
        .all()
    )

@router.post("/candidates/apply", response_model=schemas.CandidateOut, status_code=201)
async def apply(
    position_id:       int        = Form(...),
    manifesto:         str        = Form(...),
    party_affiliation: str        = Form(None),
    photo:             UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User  = Depends(require_verified),
):
    if user.role == UserRole.ELECTION_HEAD:
        raise HTTPException(403, detail="Admin cannot apply for candidacy")

    # Fix #25: Manifesto length limit
    if len(manifesto.strip()) == 0:
        raise HTTPException(400, detail="Manifesto cannot be empty")
    if len(manifesto) > 5000:
        raise HTTPException(400, detail="Manifesto must be 5000 characters or fewer")

    # Fix #4: Validate content-type (do not trust filename extension)
    if photo.content_type not in _ALLOWED_PHOTO_TYPES:
        raise HTTPException(400, detail="Profile photo must be JPG or PNG")

    # Fix #5: Enforce file size before writing to disk
    content = await photo.read()
    if len(content) > _MAX_PHOTO_BYTES:
        raise HTTPException(400, detail="Profile photo must be smaller than 5 MB")

    # Use content-type-derived extension — never the client-supplied filename
    ext  = _EXT_MAP[photo.content_type]
    dest = _PHOTO_DIR / f"cand_{user.id}_{position_id}{ext}"
    with dest.open("wb") as f:
        f.write(content)

    relative = f"uploads/candidate_photos/cand_{user.id}_{position_id}{ext}"
    try:
        return crud.apply_candidacy(
            db, user.id, position_id, manifesto,
            party_affiliation, relative,
        )
    except ValueError as e:
        raise HTTPException(400, detail=str(e))


# ── Voting ────────────────────────────────────────────────────────────────────

@router.post("/vote", response_model=schemas.VoteConfirmation)
async def cast_vote(
    ballot: schemas.HEBallotIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User  = Depends(require_verified),
):
    if user.role == UserRole.ELECTION_HEAD:
        raise HTTPException(403, detail="Admin cannot vote")
    try:
        return crud.cast_he_ballot(db, user.id, ballot, request.client.host)
    except ValueError as e:
        raise HTTPException(400, detail=str(e))

@router.get("/elections/{election_id}/has-voted",
            response_model=schemas.HasVotedOut)
async def has_voted(
    election_id: int,
    db: Session = Depends(get_db),
    user: User  = Depends(require_verified),
):
    p = crud.get_participation(db, user.id, election_id)
    if p:
        return schemas.HasVotedOut(
            has_voted=True,
            confirmation_code=p.confirmation_code,
            voted_at=p.voted_at,
        )
    return schemas.HasVotedOut(has_voted=False)


# ── Results (students — only after publication) ───────────────────────────────

@router.get("/elections/{election_id}/results",
            response_model=schemas.ElectionResults)
async def student_results(
    election_id: int,
    db: Session = Depends(get_db),
    user: User  = Depends(require_verified),
):
    e = crud.get_election(db, election_id)
    if not e:
        raise HTTPException(404, detail="Election not found")
    if e.status != ElectionStatus.RESULTS_PUBLISHED:
        raise HTTPException(403, detail="Results have not been published yet")
    try:
        return crud.get_results(db, election_id)
    except ValueError as ex:
        raise HTTPException(400, detail=str(ex))
