"""
demo_data.py — Load demo data for iVote
========================================
Creates:
  - 1 admin account
  - 25 verified students
  - 1 election with 5 positions (nomination closed, voting closed, tally done, ready to publish)
  - 1 election currently open for nominations
  - Approved candidates with SVG avatars
  - Encrypted votes (HE) from 20 students
  - Pre-computed and decrypted HE tally

Run: python demo_data.py
"""
import sys, os, json, uuid, random
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))

from backend.app.database import engine, Base, SessionLocal
from backend.app.models import (
    User, Election, Position, Candidate, VoterParticipation,
    EncryptedVote, HETally, AuditLog, Notification,
    UserRole, ElectionStatus, ApprovalStatus
)
from backend.app.security import hash_password
from backend.app import crypto as he

Base.metadata.create_all(bind=engine)

UPLOAD_BASE = Path(__file__).parent / "uploads"
(UPLOAD_BASE / "id_cards").mkdir(parents=True, exist_ok=True)
(UPLOAD_BASE / "candidate_photos").mkdir(parents=True, exist_ok=True)

now = datetime.utcnow()

FACULTIES = ["Science & Technology", "Management", "Humanities & Social Sciences", "Education", "Law"]
FIRST_NAMES = ["Aarav","Bimala","Chirag","Deepika","Eshan","Fatima","Gaurav","Hira","Ishaan","Jyoti","Kiran","Laxmi","Manoj","Nisha","Om","Priya","Rajan","Sita","Tej","Uma","Vikram","Wangchuk","Xena","Yam","Zara"]
LAST_NAMES  = ["Sharma","Thapa","Gurung","Rai","Tamang","Shrestha","Karki","Bhandari","Poudel","KC","Magar","Limbu","Sunuwar","Adhikari","Bhattarai"]

POSITIONS = [
    ("President",          1),
    ("Vice President",     1),
    ("Secretary",          1),
    ("Treasurer",          1),
    ("Members",            6),
]

MANIFESTOS = [
    "I will work tirelessly to improve campus facilities, strengthen student-administration relations, and ensure every voice is heard in academic decisions. My focus will be on digital infrastructure, mental health support, and transparent governance.",
    "My vision is a campus where every student thrives. I will establish a student grievance portal, negotiate better hostel facilities, and create a mentorship program connecting seniors with juniors across all faculties.",
    "Together we can build a more inclusive campus. I will advocate for improved library resources, expanded scholarship opportunities, and stronger industry partnerships to prepare us for the job market.",
    "Student welfare is my priority. I will push for better canteen food quality, 24/7 computer lab access, and a dedicated student activity center. I believe in actionable promises, not empty words.",
    "Education should be accessible and excellent. I will work on reducing administrative barriers, improving classroom technology, and creating more opportunities for research and innovation at our campus.",
    "I stand for a greener, more sustainable campus. I will champion eco-friendly initiatives, solar energy projects, and ensure our institution leads by example in environmental responsibility.",
    "Strong connections with alumni and industry are key to our success. I will build a robust placement cell, organize more industry visits, and ensure every graduate leaves campus career-ready.",
]


def make_avatar_svg(name: str, color1="#c0392b", color2="#0d1b2a") -> str:
    initials = "".join(p[0].upper() for p in name.split()[:2])
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200" viewBox="0 0 200 200">
  <defs><linearGradient id="g" x1="0%" y1="0%" x2="100%" y2="100%">
    <stop offset="0%" style="stop-color:{color1}"/>
    <stop offset="100%" style="stop-color:{color2}"/>
  </linearGradient></defs>
  <rect width="200" height="200" fill="url(#g)"/>
  <text x="100" y="118" font-family="Georgia,serif" font-size="70" font-weight="bold"
        fill="white" text-anchor="middle" opacity="0.9">{initials}</text>
</svg>'''


def make_id_card_svg(name: str, tu_reg: str, faculty: str) -> str:
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="400" height="250" viewBox="0 0 400 250">
  <rect width="400" height="250" rx="14" fill="#0d1b2a"/>
  <rect x="0" y="0" width="400" height="58" rx="14" fill="#c0392b"/>
  <rect x="0" y="44" width="400" height="14" fill="#c0392b"/>
  <text x="200" y="34" font-family="Georgia,serif" font-size="16" font-weight="bold" fill="white" text-anchor="middle">Tribhuvan University</text>
  <text x="200" y="51" font-family="Arial,sans-serif" font-size="10" fill="rgba(255,255,255,0.7)" text-anchor="middle">STUDENT IDENTITY CARD</text>
  <rect x="18" y="74" width="68" height="84" rx="8" fill="#162032" stroke="#f0a500" stroke-width="1.5"/>
  <text x="52" y="122" font-family="Georgia,serif" font-size="28" font-weight="bold" fill="rgba(255,255,255,0.2)" text-anchor="middle">{name[0].upper()}</text>
  <text x="102" y="96" font-family="Arial,sans-serif" font-size="10" fill="rgba(255,255,255,0.5)">NAME</text>
  <text x="102" y="112" font-family="Georgia,serif" font-size="13" font-weight="bold" fill="white">{name}</text>
  <text x="102" y="132" font-family="Arial,sans-serif" font-size="10" fill="rgba(255,255,255,0.5)">TU REG. NO.</text>
  <text x="102" y="147" font-family="Arial,sans-serif" font-size="12" fill="#f0a500">{tu_reg}</text>
  <text x="102" y="166" font-family="Arial,sans-serif" font-size="10" fill="rgba(255,255,255,0.5)">FACULTY</text>
  <text x="102" y="181" font-family="Arial,sans-serif" font-size="11" fill="white">{faculty}</text>
  <text x="200" y="228" font-family="Arial,sans-serif" font-size="9" fill="rgba(255,255,255,0.3)" text-anchor="middle">Valid for Academic Year 2024-2025</text>
</svg>'''


def run():
    db = SessionLocal()
    try:
        # Clean slate (keep admin if exists)
        existing_admin = db.query(User).filter(User.role == UserRole.ELECTION_HEAD).first()
        print("Clearing existing demo data…")
        for model in [AuditLog, Notification, HETally, EncryptedVote, VoterParticipation, Candidate, Position, Election]:
            db.query(model).delete()
        db.query(User).filter(User.role != UserRole.ELECTION_HEAD).delete()
        db.commit()

        # ── Admin ──────────────────────────────────────────────────────────────
        if not existing_admin:
            admin = User(email="admin@ivote.com", password_hash=hash_password("admin123"),
                         full_name="Election Head", tu_registration_number="ADMIN-001",
                         faculty="Administration", year=0, role=UserRole.ELECTION_HEAD,
                         is_verified=True, is_active=True)
            db.add(admin)
            db.flush()
            admin_id = admin.id
        else:
            admin_id = existing_admin.id
        print(f"  ✓  Admin: admin@ivote.com / admin123")

        # ── Students ───────────────────────────────────────────────────────────
        students = []
        colors = [("#c0392b","#0d1b2a"),("#0d1b2a","#1e3048"),("#27ae60","#145a32"),
                  ("#2980b9","#1a3a5c"),("#f0a500","#7a5500"),("#8e44ad","#4a235a")]
        for i, (fn, ln) in enumerate(zip(FIRST_NAMES, LAST_NAMES)):
            name    = f"{fn} {ln}"
            email   = f"{fn.lower()}.{ln.lower()}{i+1}@student.tu.edu.np"
            tu_reg  = f"2-2-0{i+1:02d}-{100+i:03d}-2021"
            faculty = FACULTIES[i % len(FACULTIES)]
            year    = (i % 4) + 1
            # Save ID card SVG
            idcard_path = UPLOAD_BASE / "id_cards" / f"id_{tu_reg.replace('-','_')}.svg"
            idcard_path.write_text(make_id_card_svg(name, tu_reg, faculty))
            u = User(email=email, password_hash=hash_password("student123"),
                     full_name=name, tu_registration_number=tu_reg,
                     faculty=faculty, year=year, role=UserRole.STUDENT,
                     is_verified=True, is_active=True,
                     id_card_path=f"uploads/id_cards/id_{tu_reg.replace('-','_')}.svg")
            db.add(u)
            students.append(u)
        db.flush()
        print(f"  ✓  {len(students)} students created (password: student123)")

        # ── Election 1: Closed, tally done, ready to publish ───────────────────
        e1 = Election(
            name="Student Union Election 2024-25",
            description="Annual student union election for all positions.",
            nomination_start = now - timedelta(days=20),
            nomination_end   = now - timedelta(days=14),
            voting_start     = now - timedelta(days=13),
            voting_end       = now - timedelta(days=1),
            status           = ElectionStatus.CLOSED,
            candidates_locked= True,
            created_by       = admin_id,
        )
        db.add(e1); db.flush()

        # Generate HE keys for e1
        pk1, sk1 = he.generate_keypair(1024)   # 1024-bit for demo speed
        e1.he_public_key_json  = he.pub_to_json(pk1)
        e1.he_private_key_json = he.priv_to_json(sk1)
        e1.he_key_fingerprint  = he.fingerprint(pk1)

        # Positions for e1
        positions1 = []
        for pname, max_v in POSITIONS:
            p = Position(election_id=e1.id, name=pname, max_votes=max_v)
            db.add(p); positions1.append(p)
        db.flush()

        # Candidates — 2-3 per single-seat, 8 for Members
        cand_users = students[:20]
        cand_objs  = []
        per_pos = [2, 2, 2, 2, 8]   # candidates per position
        user_idx = 0
        for pos, num in zip(positions1, per_pos):
            for j in range(num):
                u = cand_users[user_idx % len(cand_users)]
                user_idx += 1
                name  = u.full_name
                color = colors[user_idx % len(colors)]
                photo_path = UPLOAD_BASE / "candidate_photos" / f"cand_{u.id}_{pos.id}.svg"
                photo_path.write_text(make_avatar_svg(name, *color))
                c = Candidate(
                    user_id=u.id, position_id=pos.id,
                    manifesto=MANIFESTOS[user_idx % len(MANIFESTOS)],
                    party_affiliation=random.choice(["Progressive Union","Democratic Front","Student Alliance",None,None]),
                    photo_path=f"uploads/candidate_photos/cand_{u.id}_{pos.id}.svg",
                    approval_status=ApprovalStatus.APPROVED,
                    approved_at=now - timedelta(days=15),
                    profile_views=random.randint(10,120),
                )
                db.add(c); cand_objs.append((c, pos))
                # Mark user as CANDIDATE
                u.role = UserRole.CANDIDATE
        db.flush()

        # Votes from 20 students using HE
        voters = students[:20]
        participation_records = []
        encrypted_votes_data  = []

        for voter in voters:
            code = f"VT-{uuid.uuid4().hex[:8].upper()}"
            part = VoterParticipation(
                voter_id=voter.id, election_id=e1.id,
                confirmation_code=code,
                voted_at=now - timedelta(hours=random.randint(1,48)),
            )
            db.add(part); db.flush()

            for pos in positions1:
                approved_cands = [c for c, p in cand_objs if p.id == pos.id]
                if not approved_cands: continue
                n = len(approved_cands)
                max_sel = min(pos.max_votes, n)
                # Random selection
                num_sel = random.randint(1, max_sel)
                selected_indices = random.sample(range(n), num_sel)
                enc_ballot = he.encrypt_ballot(pk1, selected_indices, n)
                enc_json   = he.ballot_to_json(enc_ballot)
                ev = EncryptedVote(
                    election_id=e1.id, position_id=pos.id,
                    participation_id=part.id,
                    encrypted_ballot_json=enc_json,
                )
                db.add(ev)
        db.flush()

        # Compute homomorphic tally and decrypt
        print("  ⏳  Computing HE tally for election 1…")
        for pos in positions1:
            approved_cands = [c for c, p in cand_objs if p.id == pos.id]
            if not approved_cands: continue
            cand_order = [c.id for c in approved_cands]
            n = len(approved_cands)
            rows = db.query(EncryptedVote).filter(
                EncryptedVote.election_id==e1.id,
                EncryptedVote.position_id==pos.id
            ).all()
            ballots = [he.ballot_from_json(r.encrypted_ballot_json, pk1) for r in rows]
            enc_tally = he.homomorphic_sum(ballots, pk1, n) if ballots else [pk1.encrypt(0) for _ in range(n)]
            counts    = he.decrypt_tally(enc_tally, sk1)
            tally_row = HETally(
                election_id=e1.id, position_id=pos.id,
                candidate_order_json=json.dumps(cand_order),
                encrypted_tally_json=he.ballot_to_json(enc_tally),
                decrypted_tally_json=json.dumps(counts),
                computed_at=now - timedelta(hours=2),
                decrypted_at=now - timedelta(hours=2),
            )
            db.add(tally_row)
        e1.he_tally_completed = True
        db.flush()
        print(f"  ✓  Election 1 closed: 20 votes cast, HE tally complete, ready to publish")

        # ── Election 2: Nominations open ──────────────────────────────────────
        e2 = Election(
            name="Faculty Representatives Election 2025",
            description="Election for faculty-level student representatives.",
            nomination_start = now - timedelta(days=3),
            nomination_end   = now + timedelta(days=4),
            voting_start     = now + timedelta(days=5),
            voting_end       = now + timedelta(days=8),
            status           = ElectionStatus.NOMINATION_OPEN,
            candidates_locked= False,
            created_by       = admin_id,
        )
        db.add(e2); db.flush()
        for pname, max_v in [("Faculty President", 1), ("Faculty Secretary", 1), ("Faculty Representatives", 3)]:
            db.add(Position(election_id=e2.id, name=pname, max_votes=max_v))

        # A few pending candidates for e2
        e2_positions = db.query(Position).filter(Position.election_id==e2.id).all()
        for i, pos in enumerate(e2_positions[:2]):
            u = students[20 + i] if 20+i < len(students) else students[i]
            color = colors[(i+3) % len(colors)]
            photo_path = UPLOAD_BASE/"candidate_photos"/f"cand_{u.id}_{pos.id}.svg"
            photo_path.write_text(make_avatar_svg(u.full_name, *color))
            db.add(Candidate(
                user_id=u.id, position_id=pos.id,
                manifesto=MANIFESTOS[i],
                photo_path=f"uploads/candidate_photos/cand_{u.id}_{pos.id}.svg",
                approval_status=ApprovalStatus.PENDING,
            ))
        print(f"  ✓  Election 2 (nominations open): 2 pending candidates")

        # ── Audit logs ─────────────────────────────────────────────────────────
        audit_actions = [
            ("ELECTION_CREATED",       admin_id, e1.id, "Created: Student Union Election 2024-25"),
            ("HE_KEYS_GENERATED",      None,     e1.id, f"Paillier keys generated. Fingerprint: {e1.he_key_fingerprint}"),
            ("ELECTION_STATUS_CHANGED",None,     e1.id, "[SYSTEM] DRAFT → NOMINATION_OPEN"),
            ("ELECTION_STATUS_CHANGED",None,     e1.id, "[SYSTEM] NOMINATION_OPEN → VOTING_OPEN; HE keys generated; candidates locked"),
            ("ELECTION_STATUS_CHANGED",None,     e1.id, "[SYSTEM] VOTING_OPEN → CLOSED; running HE tally"),
            ("HE_TALLY_COMPLETED",     None,     e1.id, "Homomorphic tally complete. All verified: True"),
            ("ELECTION_CREATED",       admin_id, e2.id, "Created: Faculty Representatives Election 2025"),
        ]
        for action, uid, eid, details in audit_actions:
            db.add(AuditLog(action=action, user_id=uid, election_id=eid, details=details,
                            timestamp=now - timedelta(minutes=random.randint(1,1000))))

        db.commit()
        print("\n✅ Demo data loaded successfully!\n")
        print("════════════════════════════════════════")
        print("  Admin     : admin@ivote.com / admin123")
        print("  Students  : student.name@student.tu.edu.np / student123")
        print("  Example   : aarav.sharma1@student.tu.edu.np / student123")
        print("════════════════════════════════════════")
        print("\nElection 1 (CLOSED):  HE tally complete → go to Admin > Elections > Publish Results")
        print("Election 2 (NOM OPEN): Students can apply for candidacy → approve them in Admin > Candidates")

    except Exception as e:
        db.rollback()
        print(f"\n✗ Error: {e}")
        import traceback; traceback.print_exc()
    finally:
        db.close()


if __name__ == "__main__":
    run()
