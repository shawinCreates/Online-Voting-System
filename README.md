# iVote — Campus Election System

A full-stack online voting system for student elections, built with **FastAPI + PostgreSQL + Jinja2/Bootstrap**.

---

## Tech Stack

| Layer    | Technology                        |
|----------|-----------------------------------|
| Backend  | FastAPI (Python 3.11+)            |
| Database | PostgreSQL + SQLAlchemy ORM       |
| Frontend | HTML/CSS/JS + Jinja2 templates    |
| Auth     | JWT (python-jose) + bcrypt        |

---

## Project Structure

```
ivote/
├── backend/
│   └── app/
│       ├── main.py              # FastAPI app + HTML routes
│       ├── models.py            # SQLAlchemy models
│       ├── schemas.py           # Pydantic schemas
│       ├── crud.py              # Database operations
│       ├── auth.py              # JWT authentication
│       ├── security.py          # Password hashing
│       ├── database.py          # DB connection
│       ├── election_scheduler.py# Auto status updates
│       └── routers/
│           ├── auth.py          # /api/auth/*
│           ├── admin.py         # /api/admin/*
│           └── voting.py        # /api/* (student)
├── templates/
│   ├── base.html                # Auth page base
│   ├── base_app.html            # App layout with sidebar
│   ├── login.html
│   ├── register.html
│   ├── admin/
│   │   ├── dashboard.html
│   │   ├── students.html        # Verify/reject students
│   │   ├── elections.html       # Create & manage elections
│   │   ├── candidates.html      # Approve/reject candidates
│   │   ├── results.html         # Live vote tallies
│   │   └── audit.html           # Full audit trail + CSV export
│   └── student/
│       ├── dashboard.html
│       ├── candidates.html      # Browse candidate profiles
│       ├── vote.html            # Cast ballot
│       ├── results.html         # Published results + charts
│       └── candidacy.html       # Apply for candidacy
├── static/
│   ├── css/style.css
│   └── js/main.js
├── uploads/
│   ├── id_cards/
│   └── candidate_photos/
├── .env
├── requirements.txt
└── init_db.py
```

---

## Setup & Installation

### 1. Prerequisites
- Python 3.11+
- PostgreSQL 14+

### 2. Create PostgreSQL Database
```sql
CREATE USER ivote_user WITH PASSWORD 'ivote_pass';
CREATE DATABASE ivote_db OWNER ivote_user;
GRANT ALL PRIVILEGES ON DATABASE ivote_db TO ivote_user;
```

### 3. Configure Environment
Edit `.env`:
```
SECRET_KEY=your-very-long-random-secret-key-here
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=480
DATABASE_URL=postgresql://ivote_user:ivote_pass@localhost/ivote_db
```

### 4. Install Dependencies
```bash
pip install -r requirements.txt
```

### 5. Initialize Database & Admin Account
```bash
python init_db.py
```
Default admin: `admin@ivote.edu` / `Admin@123`

### 6. Run the Application
```bash
cd backend
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Visit: **http://localhost:8000**

---

## System Workflow

### Phase 1 — Preparation
1. Admin logs in → Creates election with positions & date ranges
2. Students register with TU number + ID card upload
3. Admin verifies/rejects students → verified students get email notification
4. Admin opens nominations → verified students can apply for candidacy
5. Admin reviews candidate applications → approves/rejects with optional reason
6. Admin locks candidate list when nominations close

### Phase 2 — Voting
1. Admin opens voting (manually or automatic by schedule)
2. All verified students receive notification
3. Students browse candidate profiles & manifestos
4. Students cast secret ballot with confirmation prompt
5. Vote is recorded anonymously (voter identity separated from choices)
6. Student receives unique confirmation code
7. Admin monitors participation stats (no individual vote visibility)

### Phase 3 — Results
1. System auto-closes election at voting end time
2. Admin reviews vote tallies in admin panel
3. Admin publishes results → all students notified
4. Results displayed with bar charts, pie charts, winner crowns
5. Full audit trail available for export (CSV)

---

## Key Security Features

| Feature | Implementation |
|---------|---------------|
| Vote anonymity | Votes stored without voter_id; participation tracked separately |
| Duplicate prevention | UniqueConstraint on (voter_id, election_id) |
| Role-based access | JWT with role claims; admin/student route guards |
| Audit logging | Every admin action logged with timestamp + IP |
| Password security | bcrypt hashing via passlib |
| Admin constraints | Cannot modify votes, cannot see who voted for whom |

---

## API Endpoints

### Authentication (`/api/auth/`)
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/login` | Login (returns JWT) |
| POST | `/register` | Student registration |
| GET | `/me` | Current user info |
| GET | `/notifications` | User notifications |
| POST | `/notifications/read` | Mark notifications read |

### Admin (`/api/admin/`)
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/stats` | Dashboard statistics |
| GET | `/students/pending` | Pending verifications |
| GET | `/students/all` | All students |
| POST | `/students/{id}/verify` | Verify student |
| POST | `/students/{id}/reject` | Reject student |
| GET | `/candidates/pending` | Pending candidates |
| GET | `/candidates/all` | All candidates |
| POST | `/candidates/{id}/approve` | Approve candidate |
| POST | `/candidates/{id}/reject` | Reject candidate |
| GET | `/elections` | All elections |
| POST | `/elections` | Create election |
| PUT | `/elections/{id}/status` | Update status |
| POST | `/elections/{id}/lock-candidates` | Lock candidates |
| POST | `/elections/{id}/publish-results` | Publish results |
| GET | `/elections/{id}/results` | View results (admin) |
| GET | `/audit-logs` | Audit trail |
| GET | `/audit-logs/export` | Export CSV |

### Student (`/api/`)
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/elections` | All elections |
| GET | `/elections/active` | Open elections |
| GET | `/positions/{id}/candidates` | Candidates for position |
| POST | `/candidates/apply` | Apply for candidacy |
| GET | `/my-candidacy` | My applications |
| POST | `/vote` | Cast ballot |
| GET | `/elections/{id}/has-voted` | Check voted status |
| GET | `/elections/{id}/results` | Published results |

---

## User Roles

| Role | Access |
|------|--------|
| `election_head` | Full admin panel, all management features |
| `candidate` | Student features + candidacy profile |
| `student` | Browse candidates, vote, view published results |

---

## Election Status Flow

```
DRAFT → NOMINATION_OPEN → VOTING_OPEN → CLOSED → RESULTS_PUBLISHED
```

Status transitions can be:
- **Manual**: Admin clicks status button
- **Automatic**: Scheduler runs every 5 minutes and transitions based on date/time

---

## Position Configuration

When creating an election, each position has a `max_votes` field:
- **1** — President, Vice President, Secretary, Treasurer (single winner)
- **2–6** — Members (voters can select multiple candidates up to max_votes)

