"""
iVote Demo Data Generator
Downloads real images from the web for candidates and ID cards.

Run: python demo_data.py
"""

import sys, os, random, uuid, time
from pathlib import Path
from datetime import datetime, timedelta

sys.path.insert(0, str(Path(__file__).parent))

from backend.app.database import SessionLocal, engine, Base
from backend.app.models import (
    User, Election, Position, Candidate, Vote,
    VoterParticipation, AuditLog, Notification,
    UserRole, ElectionStatus, ApprovalStatus
)
from backend.app.security import get_password_hash

# ─── Image Download Utility ───────────────────────────────────────────────────

def download_image(url: str, dest: Path, retries: int = 3) -> bool:
    """Download an image from url to dest path."""
    try:
        import urllib.request
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        req = urllib.request.Request(url, headers=headers)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(req, timeout=10) as resp:
            with open(dest, "wb") as f:
                f.write(resp.read())
        return True
    except Exception as e:
        if retries > 0:
            time.sleep(1)
            return download_image(url, dest, retries - 1)
        print(f"  ⚠  Could not download {url}: {e}")
        return False

def make_avatar_svg(name: str, dest: Path, color1="#c0392b", color2="#0d1b2a") -> str:
    """Create a simple SVG avatar as fallback."""
    initials = "".join(p[0].upper() for p in name.split()[:2])
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200" viewBox="0 0 200 200">
  <defs><linearGradient id="g" x1="0%" y1="0%" x2="100%" y2="100%">
    <stop offset="0%" style="stop-color:{color1}"/>
    <stop offset="100%" style="stop-color:{color2}"/>
  </linearGradient></defs>
  <rect width="200" height="200" fill="url(#g)"/>
  <text x="100" y="115" font-family="Georgia,serif" font-size="72" font-weight="bold"
        fill="white" text-anchor="middle" opacity="0.9">{initials}</text>
</svg>'''
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(svg)
    return str(dest)

def make_idcard_svg(name: str, tu_reg: str, faculty: str, dest: Path) -> str:
    """Create a college ID card SVG."""
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="400" height="250" viewBox="0 0 400 250">
  <rect width="400" height="250" rx="16" fill="#0d1b2a"/>
  <rect x="0" y="0" width="400" height="60" rx="16" fill="#c0392b"/>
  <rect x="0" y="44" width="400" height="16" fill="#c0392b"/>
  <text x="200" y="35" font-family="Georgia,serif" font-size="18" font-weight="bold"
        fill="white" text-anchor="middle">Tribhuvan University</text>
  <text x="200" y="52" font-family="Arial,sans-serif" font-size="11"
        fill="rgba(255,255,255,0.7)" text-anchor="middle">STUDENT IDENTITY CARD</text>
  <rect x="20" y="75" width="70" height="85" rx="8" fill="#162032" stroke="#f0a500" stroke-width="2"/>
  <text x="55" y="125" font-family="Georgia,serif" font-size="26" font-weight="bold"
        fill="rgba(255,255,255,0.2)" text-anchor="middle">{name[0].upper()}</text>
  <text x="105" y="100" font-family="Arial,sans-serif" font-size="11"
        fill="rgba(255,255,255,0.5)">NAME</text>
  <text x="105" y="116" font-family="Georgia,serif" font-size="15" font-weight="bold"
        fill="white">{name}</text>
  <text x="105" y="138" font-family="Arial,sans-serif" font-size="11"
        fill="rgba(255,255,255,0.5)">TU REG. NO.</text>
  <text x="105" y="154" font-family="Arial,sans-serif" font-size="13"
        fill="#f0a500">{tu_reg}</text>
  <text x="105" y="172" font-family="Arial,sans-serif" font-size="11"
        fill="rgba(255,255,255,0.5)">FACULTY</text>
  <text x="105" y="188" font-family="Arial,sans-serif" font-size="13"
        fill="white">{faculty}</text>
  <rect x="20" y="210" width="360" height="2" fill="rgba(255,255,255,0.1)"/>
  <text x="200" y="232" font-family="Arial,sans-serif" font-size="10"
        fill="rgba(255,255,255,0.3)" text-anchor="middle">Valid for Academic Year 2025–2026</text>
</svg>'''
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(svg)
    return str(dest)

# ─── Candidate Photo Sources ───────────────────────────────────────────────────
# Using randomuser.me API for realistic portrait photos (free, no auth needed)
# Gender alternates: male/female
CANDIDATE_PHOTO_URLS = {
    "male": [
        "https://randomuser.me/api/portraits/men/32.jpg",
        "https://randomuser.me/api/portraits/men/44.jpg",
        "https://randomuser.me/api/portraits/men/55.jpg",
        "https://randomuser.me/api/portraits/men/67.jpg",
        "https://randomuser.me/api/portraits/men/71.jpg",
        "https://randomuser.me/api/portraits/men/83.jpg",
        "https://randomuser.me/api/portraits/men/12.jpg",
        "https://randomuser.me/api/portraits/men/25.jpg",
    ],
    "female": [
        "https://randomuser.me/api/portraits/women/44.jpg",
        "https://randomuser.me/api/portraits/women/32.jpg",
        "https://randomuser.me/api/portraits/women/55.jpg",
        "https://randomuser.me/api/portraits/women/67.jpg",
        "https://randomuser.me/api/portraits/women/71.jpg",
        "https://randomuser.me/api/portraits/women/83.jpg",
        "https://randomuser.me/api/portraits/women/12.jpg",
        "https://randomuser.me/api/portraits/women/25.jpg",
    ],
}

# ─── Sample Data ──────────────────────────────────────────────────────────────

FACULTIES = ["Science & Technology", "Management", "Humanities & Social Sciences", "Education"]

STUDENTS = [
    # (name,  faculty, year, gender)
    ("Ram Kumar Sharma",    "Science & Technology",        3, "male"),
    ("Sita Devi Thapa",    "Management",                  2, "female"),
    ("Hari Bahadur KC",       "Humanities & Social Sciences", 4, "male"),
    ("Maya Gurung",   "Education",                   1, "female"),
    ("Bikash Adhikari",    "Science & Technology",        2, "male"),
    ("Anjali Rai",   "Management",                  3, "female"),
    ("Suresh Tamang", "Science & Technology",        4, "male"),
    ("Binita Shrestha",   "Humanities & Social Sciences", 2, "female"),
    ("Deepak Ghimire",    "Management",                  1, "male"),
    ("Kabita Khadka",        "Education",                   3, "female"),
    ("Nirajan Pandey",        "Science & Technology",        2, "male"),
    ("Rashmi Karki",          "Management",                  4, "female"),
    ("Anil Subedi",         "Humanities & Social Sciences", 3, "male"),
    ("Pooja Bhandari",      "Education",                   2, "female"),
    ("Roshan Magar",     "Science & Technology",        1, "male"),
    ("Sabina Neupane",      "Management",                  3, "female"),
    ("Santosh Poudel",     "Science & Technology",        4, "male"),
    ("Urmila Sharma",      "Humanities & Social Sciences", 2, "female"),
    ("Bibek Devkota",         "Management",                  3, "male"),
    ("Laxmi Gautam",         "Education",                   1, "female"),
    ("Manish Thapa",         "Science & Technology",        2, "male"),
    ("Nisha Maharjan",         "Management",                  4, "female"),
    # Pending students (not yet verified)
    ("Prakash Limbu",      "Science & Technology",        1, "male"),
    ("Sarita Chaudhary",    "Management",                  2, "female"),
    ("Ashish Dangol",         "Education",                   3, "male"),
    ("Kriti Acharya",        "Humanities & Social Sciences", 2, "female"),
]

POSITIONS_CONFIG = [
    {"name": "President",       "description": "Chief executive of the student union", "max_votes": 1},
    {"name": "Vice President",  "description": "Second-in-command of the student union", "max_votes": 1},
    {"name": "Secretary",       "description": "Administrative head of the student union", "max_votes": 1},
    {"name": "Treasurer",       "description": "Financial head of the student union", "max_votes": 1},
    {"name": "Members",         "description": "General members of the student union", "max_votes": 4},
]

PARTIES = ["Nebisangh", "ANNFSU", "AAKHIL", "Independent"]

MANIFESTOS = [
    """My vision for {position} is built on three pillars: Quality, Equity, and Innovation.

I will work tirelessly to:
• Modernize campus facilities and ensure round-the-clock library access
• Establish a student grievance redressal cell with 48-hour response time
• Launch a peer mentorship program connecting seniors with freshers
• Negotiate discounts at campus canteens and nearby eateries
• Create a dedicated startup incubation space for student entrepreneurs
• Introduce monthly town-hall meetings between students and administration

Together we can transform our campus into a model institution. Your vote is your voice!""",

    """As your {position}, I commit to transparent and accountable leadership.

My action plan:
• Publish monthly financial reports of student union funds
• Create online portal for submitting and tracking complaints
• Organize at least 6 cultural and sports events every semester
• Partner with industries for internship and placement opportunities
• Improve Wi-Fi coverage across all campus buildings
• Advocate for mental health resources and counseling services
• Ensure hostel improvements — hot water, better security, cleaner mess

I have served as class representative for 2 years — I know what students need!""",

    """Standing for {position}, I bring fresh ideas and proven dedication.

My promises to you:
• Digitize all administrative processes — no more long queues
• Launch an iVote-powered feedback system for faculty evaluation
• Establish sports coaching programs and intramural tournaments
• Create a book bank where seniors donate textbooks to juniors
• Set up free printing facilities for all students
• Organize career fairs with 50+ companies each academic year
• Build an active alumni network to support job placements

I believe every student deserves the best university experience. Let's make it happen!""",

    """My campaign for {position} focuses on real, measurable change.

Key commitments:
• Reduce bureaucratic delays in document processing by 60%
• Launch scholarship drives and financial aid awareness programs
• Develop a student app for timetables, exam results, and notices
• Create safe study spaces open until midnight during exam seasons
• Advocate for gender-neutral washrooms and inclusive campus policies
• Start a community service program — giving back to Kathmandu Valley
• Hold administration accountable through regular public audits

I am not just a candidate — I am your representative. Vote wisely!""",
]

# ─── Database Helpers ─────────────────────────────────────────────────────────

BASE_DIR = Path(__file__).parent

def clear_database():
    print("\n🗑  Clearing existing demo data...")
    db = SessionLocal()
    try:
        db.query(AuditLog).delete()
        db.query(Notification).delete()
        db.query(Vote).delete()
        db.query(VoterParticipation).delete()
        db.query(Candidate).delete()
        db.query(Position).delete()
        db.query(Election).delete()
        db.query(User).filter(User.role != UserRole.ELECTION_HEAD).delete()
        db.commit()
        print("  ✓ Database cleared (admin account preserved)")
    except Exception as e:
        db.rollback()
        print(f"  ✗ Error clearing: {e}")
    finally:
        db.close()

# ─── Step 1: Create Students ──────────────────────────────────────────────────

def create_students():
    print("\n👥 Creating students with ID card images...")
    db = SessionLocal()
    created = []
    male_photo_idx = 0
    female_photo_idx = 0

    try:
        for i, (name, faculty, year, gender) in enumerate(STUDENTS, 1):
            email = f"student{i}@tu.edu.np"
            tu_reg = f"2-2-0{i:03d}-{random.randint(100,999)}-2021"
            is_verified = i <= 22  # first 22 verified, last 4 pending

            # Generate ID card SVG (works offline, always succeeds)
            id_card_path = BASE_DIR / "uploads" / "id_cards" / f"idcard_{i:02d}.svg"
            make_idcard_svg(name, tu_reg, faculty, id_card_path)

            user = User(
                email=email,
                password_hash=get_password_hash("student123"),
                full_name=name,
                tu_registration_number=tu_reg,
                faculty=faculty,
                year=year,
                role=UserRole.STUDENT,
                is_verified=is_verified,
                is_active=True,
                id_card_path=str(id_card_path.relative_to(BASE_DIR)),
            )
            db.add(user)
            created.append((user, gender))

        db.commit()
        # Refresh to get IDs
        for user, _ in created:
            db.refresh(user)

        print(f"  ✓ Created {len(created)} students ({sum(1 for _,_ in created[:22])} verified, {len(created)-22} pending)")
        return [(u, g) for u, g in created]
    except Exception as e:
        db.rollback()
        print(f"  ✗ Error: {e}")
        return []
    finally:
        db.close()

# ─── Step 2: Create Elections ─────────────────────────────────────────────────

def create_elections():
    print("\n🗳  Creating elections...")
    db = SessionLocal()
    try:
        admin = db.query(User).filter(User.role == UserRole.ELECTION_HEAD).first()
        now = datetime.utcnow()

        elections_data = [
            {
                "name": "Free Student Union (FSU) Election 2082",
                "description": "Annual election for the Free Student Union of Tribhuvan University. All verified students are eligible to vote.",
                "nom_start": now - timedelta(days=10),
                "nom_end":   now - timedelta(days=3),
                "vote_start": now - timedelta(hours=2),
                "vote_end":   now + timedelta(days=2),
                "status": ElectionStatus.VOTING_OPEN,
                "candidates_locked": True,
            },
            {
                "name": "Faculty Council Election 2082",
                "description": "Election for faculty-level student council representatives.",
                "nom_start": now + timedelta(days=5),
                "nom_end":   now + timedelta(days=12),
                "vote_start": now + timedelta(days=15),
                "vote_end":   now + timedelta(days=17),
                "status": ElectionStatus.DRAFT,
                "candidates_locked": False,
            },
            {
                "name": "Student Union Election 2081 (Completed)",
                "description": "Previous year election — results published.",
                "nom_start": now - timedelta(days=120),
                "nom_end":   now - timedelta(days=110),
                "vote_start": now - timedelta(days=107),
                "vote_end":   now - timedelta(days=105),
                "status": ElectionStatus.RESULTS_PUBLISHED,
                "candidates_locked": True,
                "results_published_at": now - timedelta(days=104),
            },
        ]

        elections = []
        for ed in elections_data:
            e = Election(
                name=ed["name"],
                description=ed["description"],
                nomination_start=ed["nom_start"],
                nomination_end=ed["nom_end"],
                voting_start=ed["vote_start"],
                voting_end=ed["vote_end"],
                status=ed["status"],
                candidates_locked=ed["candidates_locked"],
                created_by=admin.id,
                results_published_at=ed.get("results_published_at"),
            )
            db.add(e)
            db.flush()

            for pc in POSITIONS_CONFIG:
                db.add(Position(
                    election_id=e.id,
                    name=pc["name"],
                    description=pc["description"],
                    max_votes=pc["max_votes"],
                ))
            elections.append(e)

        db.commit()
        for e in elections:
            db.refresh(e)

        print(f"  ✓ Created {len(elections)} elections with {len(POSITIONS_CONFIG)} positions each")
        return elections
    except Exception as e:
        db.rollback()
        print(f"  ✗ Error: {e}")
        return []
    finally:
        db.close()

# ─── Step 3: Create Candidates with Real Photos ───────────────────────────────

def create_candidates(elections, students_with_gender):
    print("\n🏅 Creating candidates and downloading profile photos...")
    db = SessionLocal()

    male_urls   = list(CANDIDATE_PHOTO_URLS["male"])
    female_urls = list(CANDIDATE_PHOTO_URLS["female"])
    random.shuffle(male_urls)
    random.shuffle(female_urls)
    male_idx = female_idx = 0

    try:
        verified = db.query(User).filter(User.is_verified == True, User.role == UserRole.STUDENT).all()
        gender_map = {u.full_name: g for u, g in students_with_gender}

        # Assign candidates: 2 per main position, 6 for Members — across elections 0 and 2
        candidate_assignments = []

        for elec_idx in [0, 2]:
            election = elections[elec_idx]
            positions = db.query(Position).filter(Position.election_id == election.id).all()
            used = set()

            for pos in positions:
                count = 6 if pos.name == "Members" else 2
                pool = [u for u in verified if u.id not in used]
                chosen = random.sample(pool, min(count, len(pool)))
                for u in chosen:
                    used.add(u.id)
                    candidate_assignments.append((u, pos, elec_idx))

        total = len(candidate_assignments)
        print(f"  Downloading {total} candidate photos (this may take ~30 seconds)...")

        for idx, (user, pos, elec_idx) in enumerate(candidate_assignments, 1):
            gender = gender_map.get(user.full_name, "male")
            manifesto_text = random.choice(MANIFESTOS).format(position=pos.name)
            party = random.choice(PARTIES)

            # Try to download real photo
            ext = ".jpg"
            photo_rel = f"uploads/candidate_photos/cand_{user.id}_{pos.id}{ext}"
            photo_abs = BASE_DIR / photo_rel

            downloaded = False
            if gender == "female" and female_idx < len(female_urls):
                url = female_urls[female_idx]; female_idx += 1
                downloaded = download_image(url, photo_abs)
            elif male_idx < len(male_urls):
                url = male_urls[male_idx]; male_idx += 1
                downloaded = download_image(url, photo_abs)

            if not downloaded:
                # Fallback: generate SVG avatar
                svg_path = photo_abs.with_suffix(".svg")
                colors = [("#c0392b","#0d1b2a"), ("#0d1b2a","#f0a500"), ("#27ae60","#0d1b2a")]
                c1, c2 = random.choice(colors)
                make_avatar_svg(user.full_name, svg_path, c1, c2)
                photo_rel = str(svg_path.relative_to(BASE_DIR))

            status = ApprovalStatus.APPROVED
            approved_at = datetime.utcnow() - timedelta(days=random.randint(2, 8))

            cand = Candidate(
                user_id=user.id,
                position_id=pos.id,
                photo_path=photo_rel,
                manifesto=manifesto_text,
                party_affiliation=party,
                approval_status=status,
                approved_at=approved_at,
                applied_at=approved_at - timedelta(days=1),
                profile_views=random.randint(12, 280),
            )
            db.add(cand)
            user.role = UserRole.CANDIDATE

            symbol = "✓" if downloaded else "✎"
            print(f"  [{idx:2d}/{total}] {symbol} {user.full_name[:20]:<20} → {pos.name}")

        # Add 2 PENDING candidates for the active election (for demo)
        active_election = elections[0]
        active_positions = db.query(Position).filter(Position.election_id == active_election.id).all()
        already_used_ids = {c.user_id for c in db.query(Candidate).all()}
        remaining = [u for u in verified if u.id not in already_used_ids]

        if remaining and active_positions:
            for u in random.sample(remaining, min(2, len(remaining))):
                pos = random.choice(active_positions[:3])
                svg_path = BASE_DIR / "uploads" / "candidate_photos" / f"pending_{u.id}.svg"
                make_avatar_svg(u.full_name, svg_path)
                cand = Candidate(
                    user_id=u.id,
                    position_id=pos.id,
                    photo_path=str(svg_path.relative_to(BASE_DIR)),
                    manifesto=random.choice(MANIFESTOS).format(position=pos.name),
                    party_affiliation=random.choice(PARTIES),
                    approval_status=ApprovalStatus.PENDING,
                    applied_at=datetime.utcnow() - timedelta(hours=random.randint(2, 24)),
                    profile_views=0,
                )
                db.add(cand)
                print(f"  [PENDING] {u.full_name} → {pos.name}")

        db.commit()
        print(f"\n  ✓ Candidates created with real portrait photos")
    except Exception as e:
        db.rollback()
        print(f"  ✗ Error: {e}")
        import traceback; traceback.print_exc()
    finally:
        db.close()

# ─── Step 4: Create Votes ─────────────────────────────────────────────────────

def create_votes(elections):
    print("\n🗳  Simulating votes...")
    db = SessionLocal()
    try:
        verified = db.query(User).filter(User.is_verified == True).all()

        for elec_idx, turnout_pct in [(0, 0.42), (2, 0.78)]:
            election = elections[elec_idx]
            positions = db.query(Position).filter(Position.election_id == election.id).all()
            voters = random.sample(verified, int(len(verified) * turnout_pct))
            votes_n = 0

            base_time = (datetime.utcnow() - timedelta(hours=1)
                         if elec_idx == 0
                         else datetime.utcnow() - timedelta(days=106))

            for voter in voters:
                code = f"VT-{str(uuid.uuid4())[:8].upper()}"
                participation = VoterParticipation(
                    voter_id=voter.id,
                    election_id=election.id,
                    voted_at=base_time + timedelta(minutes=random.randint(0, 90)),
                    confirmation_code=code,
                )
                db.add(participation)

                for pos in positions:
                    candidates = db.query(Candidate).filter(
                        Candidate.position_id == pos.id,
                        Candidate.approval_status == ApprovalStatus.APPROVED,
                    ).all()
                    if not candidates:
                        continue
                    # For Members, vote for up to max_votes candidates
                    n_votes = min(pos.max_votes, len(candidates))
                    chosen = random.sample(candidates, n_votes) if n_votes > 1 else [random.choice(candidates)]
                    for cand in chosen:
                        db.add(Vote(
                            election_id=election.id,
                            position_id=pos.id,
                            candidate_id=cand.id,
                            voted_at=participation.voted_at,
                        ))
                        votes_n += 1

            db.commit()
            pct = int(turnout_pct * 100)
            print(f"  ✓ Election [{elec_idx}]: {len(voters)} voters ({pct}% turnout), {votes_n} vote records")

    except Exception as e:
        db.rollback()
        print(f"  ✗ Error: {e}")
    finally:
        db.close()

# ─── Step 5: Audit Logs ───────────────────────────────────────────────────────

def create_audit_logs(elections):
    print("\n📋 Creating audit logs...")
    db = SessionLocal()
    try:
        admin = db.query(User).filter(User.role == UserRole.ELECTION_HEAD).first()
        students = db.query(User).filter(User.is_verified == True).limit(6).all()
        now = datetime.utcnow()

        entries = [
            ("ELECTION_CREATED", admin.id, elections[0].id, f"Created: {elections[0].name}", 10),
            ("ELECTION_CREATED", admin.id, elections[2].id, f"Created: {elections[2].name}", 125),
            ("ELECTION_STATUS_CHANGED", admin.id, elections[0].id, "Status → NOMINATION_OPEN", 9),
            ("ELECTION_STATUS_CHANGED", admin.id, elections[0].id, "Status → VOTING_OPEN", 0),
            ("CANDIDATES_LOCKED",       admin.id, elections[0].id, "Candidate list locked", 3),
            ("ELECTION_STATUS_CHANGED", admin.id, elections[2].id, "Status → RESULTS_PUBLISHED", 104),
            ("STUDENT_VERIFIED",  admin.id, None, f"Verified: {students[0].full_name}", 8),
            ("STUDENT_VERIFIED",  admin.id, None, f"Verified: {students[1].full_name}", 8),
            ("STUDENT_VERIFIED",  admin.id, None, f"Verified: {students[2].full_name}", 7),
            ("CANDIDATE_APPROVED", admin.id, elections[0].id, "Approved candidate for President", 4),
            ("CANDIDATE_APPROVED", admin.id, elections[0].id, "Approved candidate for Vice President", 4),
            ("CANDIDATE_APPROVED", admin.id, elections[0].id, "Approved candidate for Secretary", 3),
            ("VOTE_CAST", students[0].id if students else None, elections[0].id, "Vote cast successfully", 0),
            ("VOTE_CAST", students[1].id if len(students) > 1 else None, elections[0].id, "Vote cast successfully", 0),
        ]

        for action, user_id, election_id, details, days_ago in entries:
            db.add(AuditLog(
                action=action,
                user_id=user_id,
                election_id=election_id,
                details=details,
                ip_address=f"192.168.1.{random.randint(10, 200)}",
                timestamp=now - timedelta(days=days_ago, hours=random.randint(0, 8)),
            ))

        db.commit()
        print(f"  ✓ Created {len(entries)} audit log entries")
    except Exception as e:
        db.rollback()
        print(f"  ✗ Error: {e}")
    finally:
        db.close()

# ─── Summary ─────────────────────────────────────────────────────────────────

def print_summary():
    print("\n" + "=" * 68)
    print("  DEMO CREDENTIALS".center(68))
    print("=" * 68)
    print("\n  👨‍💼  ADMIN (Election Head)")
    print("       Email   : admin@ivote.edu")
    print("       Password: Admin@123")
    print("\n  👨‍🎓  STUDENTS  (22 verified, 4 pending)")
    print("       Email   : ram.sharma@tu.edu.np  →  nisha.mah@tu.edu.np")
    print("       Password: student123")
    print("\n  📌  SYSTEM STATE")
    print("       • FSU Election 2082       — VOTING OPEN  (closes in 2 days)")
    print("       • Faculty Council 2082    — DRAFT        (upcoming)")
    print("       • Student Union 2081      — RESULTS PUBLISHED")
    print("       • Candidate photos        — real portraits from randomuser.me")
    print("       • ID card images          — SVG cards with TU branding")
    print("\n  🎯  QUICK DEMO FLOW")
    print("       1. Admin login → verify pending students in Students tab")
    print("       2. Admin → approve pending candidates in Candidates tab")
    print("       3. Student login → browse candidates, cast vote")
    print("       4. Admin → view live results, publish when ready")
    print("=" * 68 + "\n")

# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    print("=" * 68)
    print("  iVote Demo Data Generator  v2.0".center(68))
    print("=" * 68)
    print("\n  This will clear existing non-admin data and create fresh demo data.")
    print("  Candidate photos will be downloaded from randomuser.me")
    print("  (SVG avatars used as fallback if internet is unavailable)\n")

    resp = input("  Continue? (yes/no): ").strip().lower()
    if resp != "yes":
        print("  Cancelled.")
        return

    clear_database()
    students_with_gender = create_students()
    elections = create_elections()

    if students_with_gender and elections:
        create_candidates(elections, students_with_gender)
        create_votes(elections)
        create_audit_logs(elections)

    print("\n" + "=" * 68)
    print("  ✅  DEMO DATA READY!".center(68))
    print("=" * 68)
    print_summary()

if __name__ == "__main__":
    main()