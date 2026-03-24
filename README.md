# iVote 3.0 — Campus Election System

A production-grade online voting system with **Paillier Homomorphic Encryption**.
Votes are encrypted in the browser — the server never sees plaintext choices.

---

## Tech Stack

| Layer      | Technology                                  |
|------------|---------------------------------------------|
| Backend    | FastAPI (Python 3.11+)                      |
| Database   | PostgreSQL + SQLAlchemy 2.0                 |
| Scheduler  | APScheduler (background, not a while-loop)  |
| Frontend   | HTML / CSS / JS + Jinja2                    |
| Auth       | JWT (python-jose) + bcrypt                  |
| Encryption | Paillier HE (`phe`) + Browser BigInt        |

---

## Setup

### 1. Prerequisites
- Python 3.11+
- PostgreSQL running locally
- Database named `ivote` (or update `.env`)

### 2. Install dependencies
```bash
cd ivote/backend
pip install -r ../requirements.txt
```

### 3. Configure `.env`
```
DATABASE_URL=postgresql://postgres:yourpassword@localhost/ivote
SECRET_KEY=your-long-random-secret-key
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=480
```

### 4. Initialize database
```bash
cd ivote
python init_db.py
```

### 5. (Optional) Load demo data
```bash
python demo_data.py
```

### 6. Start the server
```bash
cd backend
python -m uvicorn app.main:app --reload
```

Open **http://127.0.0.1:8000**

---

## Credentials

| Role          | Email                               | Password    |
|---------------|-------------------------------------|-------------|
| Election Head | admin@ivote.com                     | admin123    |
| Students      | aarav.sharma1@student.tu.edu.np     | student123  |
| (all students follow the same pattern)                      |

---

## Election Lifecycle

```
DRAFT
  ↓  (automatic — nomination_start reached)
NOMINATION_OPEN        students apply for candidacy; admin approves
  ↓  (automatic — voting_start reached)
VOTING_OPEN            Paillier keys generated + candidates locked automatically
                       students cast HE-encrypted ballots in browser
  ↓  (automatic — voting_end reached)
CLOSED                 HE tally runs automatically (aggregate → decrypt)
  ↓  (manual — admin clicks Publish Results)
RESULTS_PUBLISHED      students can view results
```

**The admin's only manual actions are:**
1. Create an election (set dates + positions)
2. Approve student registrations
3. Approve / reject candidate applications
4. (Optional) Lock candidates early
5. Publish results after reviewing the tally

---

## Paillier HE — How It Works

**Key generation** — 2048-bit Paillier key pair generated automatically when voting opens.

**Vote encryption** — In the browser, `Paillier.encryptBallot()` builds a binary vector
`[0,1,0,...]` and encrypts each slot: `E(m) = g^m · r^n mod n²`.
The plaintext never leaves the browser.

**Homomorphic tally** — Column-wise multiplication of ciphertexts:
`E(v₁) · E(v₂) · ... = E(v₁+v₂+...)`.
No private key used at this step.

**Decryption** — Private key decrypts only the final aggregate.
Individual votes are **mathematically impossible** to recover.

**Verification** — Anyone can re-run the homomorphic sum on stored ciphertexts
and confirm the decrypted totals match.

---

## Project Structure

```
ivote/
├── backend/app/
│   ├── main.py          FastAPI app + routes
│   ├── models.py        8 SQLAlchemy tables
│   ├── schemas.py       Pydantic I/O schemas
│   ├── crud.py          All DB operations
│   ├── crypto.py        Paillier HE wrapper
│   ├── auth.py          JWT + dependency guards
│   ├── security.py      bcrypt
│   ├── database.py      DB connection
│   ├── scheduler.py     APScheduler lifecycle automation
│   └── routers/
│       ├── auth.py      /api/auth/*
│       ├── admin.py     /api/admin/*
│       └── voting.py    /api/*
├── templates/
│   ├── login.html / register.html
│   ├── admin/  (dashboard, elections, students, candidates, results, audit)
│   └── student/(dashboard, candidates, vote, results, candidacy)
├── static/css/style.css
├── static/js/main.js    (includes Paillier BigInt browser encryption)
├── init_db.py
├── demo_data.py
└── requirements.txt
```
