from pydantic import BaseModel, EmailStr, Field, field_validator
from datetime import datetime
from typing import Optional, List
from .models import UserRole, ElectionStatus, ApprovalStatus

class UserBase(BaseModel):
    email: EmailStr
    full_name: str
    tu_registration_number: str
    faculty: str
    year: int

class UserCreate(UserBase):
    password: str

class UserResponse(UserBase):
    id: int
    role: UserRole
    is_verified: bool
    is_active: bool
    created_at: datetime
    id_card_path: Optional[str] = None
    class Config:
        from_attributes = True

class Token(BaseModel):
    access_token: str
    token_type: str
    role: str
    full_name: str
    is_verified: bool

class TokenData(BaseModel):
    email: Optional[str] = None

class LoginRequest(BaseModel):
    email: EmailStr
    password: str

class PositionCreate(BaseModel):
    name: str
    description: Optional[str] = None
    max_votes: int = 1

class PositionResponse(BaseModel):
    id: int
    name: str
    description: Optional[str]
    max_votes: int = 1
    class Config:
        from_attributes = True

class ElectionCreate(BaseModel):
    name: str
    description: Optional[str] = None
    nomination_start: datetime
    nomination_end: datetime
    voting_start: datetime
    voting_end: datetime
    positions: List[PositionCreate]

    @field_validator('nomination_end')
    @classmethod
    def nomination_end_after_start(cls, v, info):
        if 'nomination_start' in info.data and v <= info.data['nomination_start']:
            raise ValueError('Nomination end must be after nomination start')
        return v

    @field_validator('voting_start')
    @classmethod
    def voting_start_after_nomination_end(cls, v, info):
        if 'nomination_end' in info.data and v < info.data['nomination_end']:
            raise ValueError('Voting start must be after or equal to nomination end')
        return v

    @field_validator('voting_end')
    @classmethod
    def voting_end_after_voting_start(cls, v, info):
        if 'voting_start' in info.data and v <= info.data['voting_start']:
            raise ValueError('Voting end must be after voting start')
        return v

class ElectionUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    nomination_start: Optional[datetime] = None
    nomination_end: Optional[datetime] = None
    voting_start: Optional[datetime] = None
    voting_end: Optional[datetime] = None

class ElectionResponse(BaseModel):
    id: int
    name: str
    description: Optional[str]
    nomination_start: datetime
    nomination_end: datetime
    voting_start: datetime
    voting_end: datetime
    status: ElectionStatus
    candidates_locked: bool
    created_at: datetime
    results_published_at: Optional[datetime] = None
    positions: List[PositionResponse]
    class Config:
        from_attributes = True

class CandidateCreate(BaseModel):
    position_id: int
    manifesto: str
    party_affiliation: Optional[str] = None

class CandidateResponse(BaseModel):
    id: int
    user_id: int
    position_id: int
    manifesto: Optional[str]
    party_affiliation: Optional[str]
    photo_path: Optional[str]
    approval_status: ApprovalStatus
    rejection_reason: Optional[str]
    profile_views: int
    applied_at: datetime
    approved_at: Optional[datetime]
    user: UserResponse
    position: PositionResponse
    class Config:
        from_attributes = True

class VoteCreate(BaseModel):
    position_id: int
    candidate_id: int

class BallotSubmit(BaseModel):
    election_id: int
    votes: List[VoteCreate]

class VoteConfirmation(BaseModel):
    confirmation_code: str
    timestamp: datetime
    message: str

class CandidateResult(BaseModel):
    candidate_id: int
    candidate_name: str
    photo_path: Optional[str]
    party_affiliation: Optional[str]
    vote_count: int
    percentage: float
    is_winner: bool = False

class PositionResult(BaseModel):
    position_id: int
    position_name: str
    max_votes: int
    candidates: List[CandidateResult]
    total_votes: int

class ElectionResults(BaseModel):
    election_id: int
    election_name: str
    total_eligible_voters: int
    total_votes_cast: int
    turnout_percentage: float
    positions: List[PositionResult]
    published_at: Optional[datetime]

class AuditLogResponse(BaseModel):
    id: int
    action: str
    user_id: Optional[int]
    election_id: Optional[int]
    details: Optional[str]
    ip_address: Optional[str]
    timestamp: datetime
    user: Optional[UserResponse]
    class Config:
        from_attributes = True

class NotificationResponse(BaseModel):
    id: int
    title: str
    message: str
    is_read: bool
    notification_type: str
    created_at: datetime
    class Config:
        from_attributes = True

class RejectRequest(BaseModel):
    reason: Optional[str] = None

class ElectionStatusUpdate(BaseModel):
    status: ElectionStatus
