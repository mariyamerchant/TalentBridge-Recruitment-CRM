
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)

DB_PATH = DATA_DIR / "recruitment_crm.db"


def get_db():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def init_db():
    with get_db() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL COLLATE NOCASE UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('admin', 'hr', 'vendor')),
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS candidates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL COLLATE NOCASE UNIQUE,
            phone TEXT,
            skills TEXT,
            experience_years REAL NOT NULL DEFAULT 0,
            education TEXT,
            location TEXT,
            status TEXT NOT NULL DEFAULT 'Available',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT,
            required_skills TEXT NOT NULL,
            location TEXT,
            required_experience REAL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'Open',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            candidate_id INTEGER NOT NULL,
            job_id INTEGER NOT NULL,
            stage TEXT NOT NULL DEFAULT 'New',
            applied_at TEXT NOT NULL,
            notes TEXT,
            vendor_id INTEGER,
            UNIQUE(candidate_id, job_id),
            FOREIGN KEY(candidate_id)
                REFERENCES candidates(id) ON DELETE RESTRICT,
            FOREIGN KEY(job_id)
                REFERENCES jobs(id) ON DELETE RESTRICT,
            FOREIGN KEY(vendor_id)
                REFERENCES users(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS interviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            application_id INTEGER NOT NULL,
            interview_date TEXT NOT NULL,
            interview_time TEXT NOT NULL,
            mode TEXT DEFAULT 'Online',
            status TEXT NOT NULL DEFAULT 'Scheduled',
            notes TEXT,
            FOREIGN KEY(application_id)
                REFERENCES applications(id) ON DELETE RESTRICT
        );
        """)

        # Safely add profile URL to existing candidate databases
        existing_candidate_columns = {
            row["name"]
            for row in db.execute(
                "PRAGMA table_info(candidates)"
            ).fetchall()
        }

        if "profile_url" not in existing_candidate_columns:
            db.execute(
                "ALTER TABLE candidates ADD COLUMN profile_url TEXT"
            )

        # Safely add interview details
        interview_columns = {
            "interviewer_name": "TEXT",
            "interview_round": "TEXT",
            "feedback": "TEXT",
        }

        existing_interview_columns = {
            row["name"]
            for row in db.execute(
                "PRAGMA table_info(interviews)"
            ).fetchall()
        }

        for column_name, column_type in interview_columns.items():
            if column_name not in existing_interview_columns:
                db.execute(
                    f"ALTER TABLE interviews ADD COLUMN "
                    f"{column_name} {column_type}"
                )

        # Safely add resume fields
        candidate_columns = {
            "resume_filename": "TEXT",
            "resume_text": "TEXT",
        }

        existing_candidate_columns = {
            row["name"]
            for row in db.execute(
                "PRAGMA table_info(candidates)"
            ).fetchall()
        }

        for column_name, column_type in candidate_columns.items():
            if column_name not in existing_candidate_columns:
                db.execute(
                    f"ALTER TABLE candidates ADD COLUMN "
                    f"{column_name} {column_type}"
                )

        # Safely add source platform
        existing_candidate_columns = {
            row["name"]
            for row in db.execute(
                "PRAGMA table_info(candidates)"
            ).fetchall()
        }

        if "source_platform" not in existing_candidate_columns:
            db.execute(
                "ALTER TABLE candidates ADD COLUMN source_platform TEXT"
            )

        # Safely add vendor ownership to existing applications
        existing_application_columns = {
            row["name"]
            for row in db.execute(
                "PRAGMA table_info(applications)"
            ).fetchall()
        }

        if "vendor_id" not in existing_application_columns:
            db.execute("""
                ALTER TABLE applications
                ADD COLUMN vendor_id INTEGER
                REFERENCES users(id) ON DELETE SET NULL
            """)

        # Index for faster vendor-specific application filtering
        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_applications_vendor_id
            ON applications(vendor_id)
        """)


if __name__ == "__main__":
    init_db()
    print("Database updated successfully!")
    print("Location:", DB_PATH)
