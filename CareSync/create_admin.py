"""
Run this ONCE after first launch to create the admin account.

Usage:
    python create_admin.py
"""
from run import app
from app import db
from app.models import User
from werkzeug.security import generate_password_hash

ADMIN_NAME     = "Admin Receptionist"
ADMIN_EMAIL    = "admin@caresync.local"
ADMIN_PASSWORD = "Admin@CareSync1"

with app.app_context():
    existing = User.query.filter_by(email=ADMIN_EMAIL).first()
    if existing:
        print(f"[!] Admin already exists: {ADMIN_EMAIL}")
        print(f"    Login at: http://localhost:5000/admin/")
    else:
        admin = User(
            name          = ADMIN_NAME,
            email         = ADMIN_EMAIL,
            password_hash = generate_password_hash(ADMIN_PASSWORD),
            role          = 'admin',
            is_active     = True
        )
        db.session.add(admin)
        db.session.commit()
        print()
        print("  ✅ Admin account created successfully!")
        print()
        print(f"  Email    : {ADMIN_EMAIL}")
        print(f"  Password : {ADMIN_PASSWORD}")
        print(f"  URL      : http://localhost:5000/admin/")
        print()
        print("  ⚠️  Change this password after first login!")
        print()
