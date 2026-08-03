"""
scripts/init_db.py — initialise SQLite schema and (optionally) seed an admin.

Usage:
    python scripts/init_db.py                # create schema only
    python scripts/init_db.py --admin EMAIL PASS
    python scripts/init_db.py --demo         # create a demo user too
"""
from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

# Allow running from project root
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import settings  # noqa: E402
from app.db import init_schema, get_connection  # noqa: E402
from app.services import auth_service  # noqa: E402
from app.models.user import UserCreate  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Initialise AutoSu Studio DB")
    parser.add_argument("--admin", nargs=2, metavar=("EMAIL", "PASS"),
                        help="Create an admin user with these credentials")
    parser.add_argument("--demo", action="store_true",
                        help="Also create a demo user (demo@autosu.local / demo1234)")
    args = parser.parse_args()

    print(f"DB path: {settings.db_path}")
    init_schema()
    print("✅ Schema created")

    conn = get_connection()
    user_count = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
    print(f"   users: {user_count}")

    if args.admin:
        email, password = args.admin
        try:
            user = auth_service.register(
                UserCreate(email=email, password=password, display_name="Admin")
            )
            # Promote to admin role
            auth_service.set_user_role(user["user"]["id"], "admin")
            print(f"✅ Admin created: {email}")
            print("   Please save the password — it cannot be recovered.")
        except auth_service.AuthError as e:
            print(f"⚠️  Admin creation skipped: {e.code}")

    if args.demo:
        try:
            auth_service.register(
                UserCreate(
                    email="demo@autosu.local",
                    password="demo1234",
                    display_name="Demo User",
                )
            )
            print("✅ Demo user created: demo@autosu.local / demo1234")
        except auth_service.AuthError:
            print("⚠️  Demo user already exists, skipping.")


if __name__ == "__main__":
    main()
