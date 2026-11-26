
from getpass import getpass
from datetime import datetime

from werkzeug.security import generate_password_hash
from database import get_db, init_db


def create_admin():
    init_db()

    print("\n=== TALENTBRIDGE ADMIN SETUP ===\n")

    full_name = input("Admin full name: ").strip()
    email = input("Admin email: ").strip().lower()

    if not full_name or not email or "@" not in email:
        print("Please enter a valid name and email.")
        return

    password = getpass("Create admin password: ")
    confirm_password = getpass("Confirm admin password: ")

    if len(password) < 12:
        print("Password must contain at least 12 characters.")
        return

    if password != confirm_password:
        print("Passwords do not match.")
        return

    password_hash = generate_password_hash(password)

    try:
        with get_db() as db:
            existing = db.execute(
                "SELECT id FROM users WHERE email = ?",
                (email,)
            ).fetchone()

            if existing:
                print("An account with this email already exists.")
                return

            db.execute(
                """
                INSERT INTO users
                (full_name, email, password_hash, role, is_active, created_at)
                VALUES (?, ?, ?, 'admin', 1, ?)
                """,
                (
                    full_name,
                    email,
                    password_hash,
                    datetime.now().isoformat(timespec="seconds")
                )
            )

        print("\nAdmin account created successfully!")
        print("You can now use these credentials to log in.")

    except Exception as error:
        print("Could not create admin account:", error)


if __name__ == "__main__":
    create_admin()
