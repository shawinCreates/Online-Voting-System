"""
iVote Database Initialization Script
Creates the admin account and sets up the database.

Usage:
    python init_db.py
"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))

from backend.app.database import engine, Base, SessionLocal
from backend.app.models import User, UserRole
from backend.app.security import get_password_hash

def init():
    print("Creating database tables...")
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        admin = db.query(User).filter(User.role == UserRole.ELECTION_HEAD).first()
        if admin:
            print(f"Admin already exists: {admin.email}")
            return
        admin = User(
            email="admin@ivote.com",
            password_hash=get_password_hash("admin123"),
            full_name="Election Head",
            tu_registration_number="ADMIN-001",
            faculty="Administration",
            year=0,
            role=UserRole.ELECTION_HEAD,
            is_verified=True
        )
        db.add(admin)
        db.commit()
        print("\n✅ Database initialized successfully!")
        print("\n📋 Admin Credentials:")
        print("   Email   : admin@ivote.com")
        print("   Password: admin123")
        print("\n⚠️  Please change the password after first login.")
    finally:
        db.close()

if __name__ == "__main__":
    init()
