"""CLI utility for bootstrapping an administrator account without storing passwords in code."""

import argparse
import getpass

from sqlmodel import Session, select

from app.database import engine, init_db
from app.models import User
from app.security import hash_password


def create_admin(email: str, full_name: str, password: str) -> None:
    init_db()
    normalized_email = email.strip().lower()
    with Session(engine) as session:
        existing = session.exec(select(User).where(User.email == normalized_email)).first()
        if existing is not None:
            existing.role = "admin"
            existing.hashed_password = hash_password(password)
            existing.is_active = True
            session.add(existing)
            session.commit()
            print(f"Updated existing user '{normalized_email}' to admin.")
            return

        admin_user = User(
            full_name=full_name.strip(),
            email=normalized_email,
            hashed_password=hash_password(password),
            role="admin",
            is_active=True,
        )
        session.add(admin_user)
        session.commit()
        print(f"Created admin user '{normalized_email}'.")


def main() -> None:
    parser = argparse.ArgumentParser(description="RailConnect admin management CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    admin_cmd = subparsers.add_parser("create-admin", help="Create or promote an admin user")
    admin_cmd.add_argument("--email", required=True, help="Admin email address")
    admin_cmd.add_argument("--name", default="Railway Admin", help="Admin full name")
    admin_cmd.add_argument("--password", help="Admin password (prompted securely if omitted)")

    args = parser.parse_args()
    if args.command == "create-admin":
        password = args.password or getpass.getpass("Admin password: ")
        create_admin(email=args.email, full_name=args.name, password=password)


if __name__ == "__main__":
    main()
