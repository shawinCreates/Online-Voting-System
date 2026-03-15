from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Form, Request
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
import shutil, os
from pathlib import Path

from ..database import get_db
from ..auth import (authenticate_user, create_access_token, get_current_user,
                    get_current_verified_user, ACCESS_TOKEN_EXPIRE_MINUTES)
from ..models import User, UserRole
from .. import schemas, crud
from datetime import timedelta

router = APIRouter(prefix="/api/auth", tags=["Authentication"])

# Anchor uploads to project root (same dir that main.py mounts /uploads from)
_BASE_DIR = Path(__file__).resolve().parent.parent.parent.parent
UPLOAD_DIR = _BASE_DIR / "uploads" / "id_cards"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

@router.post("/login", response_model=schemas.Token)
async def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = authenticate_user(db, form_data.username, form_data.password)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email or password")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled")
    token = create_access_token({"sub": user.email}, timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    return schemas.Token(access_token=token, token_type="bearer", role=user.role.value, full_name=user.full_name, is_verified=user.is_verified)

@router.post("/register", response_model=schemas.UserResponse)
async def register(
    email: str = Form(...), full_name: str = Form(...), tu_registration_number: str = Form(...),
    faculty: str = Form(...), year: int = Form(...), password: str = Form(...),
    id_card: UploadFile = File(...), db: Session = Depends(get_db)
):
    if crud.get_user_by_email(db, email):
        raise HTTPException(status_code=400, detail="Email already registered")
    if crud.get_user_by_tu_number(db, tu_registration_number):
        raise HTTPException(status_code=400, detail="TU Registration number already registered")
    allowed = ["image/jpeg", "image/png", "image/jpg", "application/pdf"]
    if id_card.content_type not in allowed:
        raise HTTPException(status_code=400, detail="Only JPG, PNG, or PDF allowed")
    ext = os.path.splitext(id_card.filename)[1].lower()
    file_path = UPLOAD_DIR / f"idcard_{tu_registration_number}{ext}"
    with file_path.open("wb") as buffer:
        shutil.copyfileobj(id_card.file, buffer)
    # Store path relative to uploads root so it resolves via /uploads/ URL
    relative_path = f"uploads/id_cards/idcard_{tu_registration_number}{ext}"
    user_data = schemas.UserCreate(email=email, full_name=full_name, tu_registration_number=tu_registration_number,
                                   faculty=faculty, year=year, password=password)
    return crud.create_user(db, user_data, relative_path)

@router.get("/me", response_model=schemas.UserResponse)
async def get_me(current_user: User = Depends(get_current_user)):
    return current_user

@router.get("/notifications", response_model=list[schemas.NotificationResponse])
async def get_notifications(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return crud.get_user_notifications(db, current_user.id)

@router.post("/notifications/read")
async def mark_read(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    crud.mark_notifications_read(db, current_user.id)
    return {"message": "Marked as read"}
