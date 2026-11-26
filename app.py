import os
import sqlite3
from datetime import date, datetime
from flask import render_template
from urllib.parse import urlparse

from flask import (
    Flask, render_template, request, redirect, url_for,
    flash, send_from_directory, session
)
from database import get_db, init_db

from pathlib import Path
from uuid import uuid4
from werkzeug.utils import secure_filename
from resume_parser import extract_resume_text
from functools import wraps
from werkzeug.security import check_password_hash
from flask_wtf.csrf import CSRFProtect

app = Flask(__name__)

app.secret_key = os.environ.get("TALENTBRIDGE_SECRET_KEY")
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=False,
    PERMANENT_SESSION_LIFETIME=1800,
    MAX_CONTENT_LENGTH=5 * 1024 * 1024
)



if not app.secret_key:
    raise RuntimeError("TALENTBRIDGE_SECRET_KEY is not configured.")
csrf = CSRFProtect(app)
def login_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped_view


def roles_required(*allowed_roles):
    def decorator(view):
        @wraps(view)
        def wrapped_view(*args, **kwargs):
            if "user_id" not in session:
                flash("Please log in to continue.", "warning")
                return redirect(url_for("login"))

            if session.get("user_role") not in allowed_roles:
                flash("You are not authorised to access this page.", "danger")
                return redirect(url_for("login"))

            return view(*args, **kwargs)
        return wrapped_view
    return decorator

def valid_profile_url(value):
    if not value:
        return True

    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


@app.route("/login", methods=["GET", "POST"])
def login():

    if session.get("user_id"):
        if session.get("user_role") == "vendor":
            return redirect(url_for("vendors"))
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        db = get_db()

        user = db.execute("""
            SELECT id, full_name, email, password_hash, role, is_active
            FROM users
            WHERE email = ?
        """, (email,)).fetchone()

        db.close()

        if user and user["is_active"] and check_password_hash(
            user["password_hash"], password
        ):
            session.clear()
            session["user_id"] = user["id"]
            session["user_name"] = user["full_name"]
            session["user_role"] = user["role"]
            session.permanent = True

            flash("Welcome back!", "success")

            if user["role"] == "vendor":
                return redirect(url_for("vendors"))

            return redirect(url_for("dashboard"))

        flash("Invalid email or password.", "error")

    return render_template("login.html")


@app.route("/logout", methods=["POST"])
@login_required
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))



@app.route("/ivr")
@roles_required("admin", "hr")
def ivr_demo():
    return render_template("ivr.html")

@app.route("/whatsapp")
@roles_required("admin", "hr")
def whatsapp_demo():
    return render_template("whatsapp.html")

@app.route("/vendors")
def vendors():
    db = get_db()

    open_jobs = db.execute("""
        SELECT id, title, location
        FROM jobs
        WHERE status = 'Open'
        ORDER BY title
    """).fetchall()

    submissions = db.execute("""
        SELECT c.full_name, j.title AS job_title,
               a.applied_at AS submitted_at, a.stage
        FROM applications a
        JOIN candidates c ON c.id = a.candidate_id
        JOIN jobs j ON j.id = a.job_id
        ORDER BY a.id DESC
    """).fetchall()

    review_count = sum(
        1 for item in submissions
        if item["stage"] in ("New", "Submitted", "Screened", "Client Review")
    )

    db.close()

    return render_template(
        "vendors.html",
        open_jobs=open_jobs,
        submissions=submissions,
        review_count=review_count
    )


@app.route("/vendors/submit", methods=["POST"])
def vendor_submit_candidate():
    job_id = request.form.get("job_id", "").strip()
    name = request.form.get("candidate_name", "").strip()
    email = request.form.get("candidate_email", "").strip().lower()
    phone = request.form.get("candidate_phone", "").strip()
    skills = request.form.get("candidate_skills", "").strip()

    if not job_id or not name or not email or "@" not in email:
        flash("Select a job and enter candidate name and valid email.", "error")
        return redirect(url_for("vendors"))

    db = get_db()

    try:
        job = db.execute("""
            SELECT id FROM jobs
            WHERE id = ? AND status = 'Open'
        """, (job_id,)).fetchone()

        if not job:
            flash("Please select an open job.", "error")
            return redirect(url_for("vendors"))

        candidate = db.execute("""
            SELECT id FROM candidates
            WHERE email = ?
        """, (email,)).fetchone()

        if candidate:
            candidate_id = candidate["id"]
        else:
            cursor = db.execute("""
                INSERT INTO candidates
                    (full_name, email, phone, skills, created_at)
                VALUES (?, ?, ?, ?, ?)
            """, (name, email, phone, skills, date.today().isoformat()))
            candidate_id = cursor.lastrowid

        db.execute("""
            INSERT INTO applications
                (candidate_id, job_id, stage, applied_at, notes)
            VALUES (?, ?, 'Submitted', ?, ?)
        """, (
            candidate_id,
            job_id,
            date.today().isoformat(),
            "Submitted through Vendor Portal"
        ))

        db.commit()
        flash("Candidate submitted to HR successfully.", "success")

    except sqlite3.IntegrityError:
        db.rollback()
        flash("This candidate has already been submitted for that job.", "error")

    finally:
        db.close()

    return redirect(url_for("vendors"))

@app.route("/")
@roles_required("admin", "hr")
def dashboard():
    db = get_db()

    metrics = {
        "candidates": db.execute(
            "SELECT COUNT(*) FROM candidates"
        ).fetchone()[0],

        "jobs": db.execute(
            "SELECT COUNT(*) FROM jobs WHERE status = 'Open'"
        ).fetchone()[0],

        "applications": db.execute(
            "SELECT COUNT(*) FROM applications"
        ).fetchone()[0],

        "interviews": db.execute("""
            SELECT COUNT(*) FROM interviews
            WHERE interview_date >= ?
            AND status = 'Scheduled'
        """, (date.today().isoformat(),)).fetchone()[0]
    }

    pipeline = db.execute("""
        SELECT
            CASE
                WHEN stage = 'New' THEN 'New'
                WHEN stage IN ('Screened', 'Submitted', 'Client Review')
                    THEN 'In Review'
                WHEN stage = 'Interview' THEN 'Interview'
                WHEN stage IN ('Selected', 'Joined') THEN 'Selected / Joined'
                WHEN stage = 'Rejected' THEN 'Rejected'
                WHEN stage IN ('On Hold', 'Closed') THEN 'On Hold / Closed'
                ELSE 'Other'
            END AS stage_group,
            COUNT(*) AS total
        FROM applications
        GROUP BY stage_group
    """).fetchall()

    pipeline_counts = {
        row["stage_group"]: row["total"]
        for row in pipeline
    }

    recent = db.execute("""
        SELECT * FROM candidates
        ORDER BY id DESC LIMIT 5
    """).fetchall()

    db.close()

    return render_template(
        "dashboard.html",
        metrics=metrics,
        recent=recent,
        pipeline_counts=pipeline_counts
    )

# --------------------------------------------------
# CANDIDATES
# --------------------------------------------------

@app.route("/candidates")
@roles_required("admin", "hr")
def candidates():
    q = request.args.get("q", "").strip()

    db = get_db()

    if q:
        search = f"%{q}%"
        rows = db.execute("""
            SELECT * FROM candidates
            WHERE full_name LIKE ?
               OR email LIKE ?
               OR skills LIKE ?
            ORDER BY id DESC
        """, (search, search, search)).fetchall()
    else:
        rows = db.execute("""
            SELECT * FROM candidates
            ORDER BY id DESC
        """).fetchall()

    db.close()

    return render_template(
        "candidates.html",
        candidates=rows,
        q=q
    )


@app.route("/candidates/<int:candidate_id>")
@roles_required("admin", "hr")
def candidate_profile(candidate_id):
    db = get_db()

    candidate = db.execute("""
        SELECT * FROM candidates
        WHERE id = ?
    """, (candidate_id,)).fetchone()

    db.close()

    if not candidate:
        flash("Candidate not found.", "error")
        return redirect(url_for("candidates"))

    return render_template(
        "candidate_profile.html",
        candidate=candidate
    )


@app.route(
    "/candidates/<int:candidate_id>/resume",
    methods=["POST"]
)
@roles_required("admin", "hr")
def upload_candidate_resume(candidate_id):
    db = get_db()
    saved_path = None

    try:
        candidate = db.execute(
            "SELECT id FROM candidates WHERE id = ?",
            (candidate_id,)
        ).fetchone()

        if not candidate:
            flash("Candidate not found.", "error")
            return redirect(url_for("candidates"))

        resume = request.files.get("resume")

        if not resume or not resume.filename:
            flash("Please choose a resume PDF.", "error")
            return redirect(url_for(
                "candidate_profile",
                candidate_id=candidate_id
            ))

        original_name = secure_filename(resume.filename)

        if not original_name.lower().endswith(".pdf"):
            flash("Please upload a PDF resume.", "error")
            return redirect(url_for(
                "candidate_profile",
                candidate_id=candidate_id
            ))

        upload_folder = Path(app.root_path) / "uploads" / "resumes"
        upload_folder.mkdir(parents=True, exist_ok=True)

        saved_name = f"{uuid4().hex}_{original_name}"
        saved_path = upload_folder / saved_name
        resume.save(saved_path)

        resume_text = extract_resume_text(str(saved_path))

        db.execute("""
            UPDATE candidates
            SET resume_filename = ?,
                resume_text = ?
            WHERE id = ?
        """, (saved_name, resume_text, candidate_id))

        db.commit()
        flash("Resume uploaded successfully!", "success")

    except Exception:
        db.rollback()

        if saved_path and saved_path.exists():
            saved_path.unlink()

        flash(
            "Could not read or save this resume. Please try another PDF.",
            "error"
        )

    finally:
        db.close()

    return redirect(url_for(
        "candidate_profile",
        candidate_id=candidate_id
    ))


# Corrected: resume-view route is separate from the edit route.
@app.route("/candidates/<int:candidate_id>/resume")
@roles_required("admin", "hr")
def view_candidate_resume(candidate_id):
    db = get_db()

    candidate = db.execute("""
        SELECT resume_filename
        FROM candidates
        WHERE id = ?
    """, (candidate_id,)).fetchone()

    db.close()

    if not candidate:
        flash("Candidate not found.", "error")
        return redirect(url_for("candidates"))

    filename = candidate["resume_filename"]

    if not filename:
        flash("No resume has been uploaded for this candidate.", "error")
        return redirect(url_for(
            "candidate_profile",
            candidate_id=candidate_id
        ))

    upload_folder = Path(app.root_path) / "uploads" / "resumes"

    return send_from_directory(
        upload_folder,
        filename,
        as_attachment=False
    )


@app.route("/candidates/<int:candidate_id>/resume/download")
@roles_required("admin", "hr")
def download_candidate_resume(candidate_id):
    db = get_db()

    candidate = db.execute("""
        SELECT resume_filename
        FROM candidates
        WHERE id = ?
    """, (candidate_id,)).fetchone()

    db.close()

    if not candidate or not candidate["resume_filename"]:
        flash("No resume is available to download.", "error")
        return redirect(url_for(
            "candidate_profile",
            candidate_id=candidate_id
        ))

    upload_folder = Path(app.root_path) / "uploads" / "resumes"

    return send_from_directory(
        upload_folder,
        candidate["resume_filename"],
        as_attachment=True
    )


# Corrected: this decorator now belongs to edit_candidate().
@app.route(
    "/candidates/<int:candidate_id>/edit",
    methods=["GET", "POST"]
)
@roles_required("admin", "hr")
def edit_candidate(candidate_id):
    db = get_db()

    candidate = db.execute("""
        SELECT * FROM candidates
        WHERE id = ?
    """, (candidate_id,)).fetchone()

    if not candidate:
        db.close()
        flash("Candidate not found.", "error")
        return redirect(url_for("candidates"))

    if request.method == "POST":
        name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        skills = request.form.get("skills", "").strip()
        location = request.form.get("location", "").strip()
        education = request.form.get("education", "").strip()
        status = request.form.get("status", "Available").strip()
        profile_url = request.form.get("profile_url", "").strip()

        try:
            experience = float(
                request.form.get("experience_years", "0")
            )
            if experience < 0:
                raise ValueError
        except ValueError:
            db.close()
            flash("Enter valid experience (0 or more).", "error")
            return redirect(url_for(
                "edit_candidate",
                candidate_id=candidate_id
            ))

        if not name or not email or "@" not in email:
            db.close()
            flash("Enter a name and valid email address.", "error")
            return redirect(url_for(
                "edit_candidate",
                candidate_id=candidate_id
            ))

        if not valid_profile_url(profile_url):
            db.close()
            flash(
                "Enter a valid profile URL starting with http:// or https://.",
                "error"
            )
            return redirect(url_for(
                "edit_candidate",
                candidate_id=candidate_id
            ))

        try:
            db.execute("""
                UPDATE candidates
                SET full_name = ?,
                    email = ?,
                    phone = ?,
                    skills = ?,
                    experience_years = ?,
                    education = ?,
                    location = ?,
                    status = ?,
                    profile_url = ?
                WHERE id = ?
            """, (
                name,
                email,
                phone,
                skills,
                experience,
                education,
                location,
                status,
                profile_url,
                candidate_id
            ))

            db.commit()
            db.close()

            flash("Candidate profile updated successfully!", "success")
            return redirect(url_for(
                "candidate_profile",
                candidate_id=candidate_id
            ))

        except sqlite3.IntegrityError:
            db.rollback()
            db.close()
            flash(
                "This email is already used by another candidate.",
                "error"
            )
            return redirect(url_for(
                "edit_candidate",
                candidate_id=candidate_id
            ))

    db.close()

    return render_template(
        "candidate_edit.html",
        candidate=candidate
    )
@app.route("/candidates/new", methods=["GET", "POST"])
@roles_required("admin", "hr")
def add_candidate():
    if request.method == "POST":
        profile_url = request.form.get("profile_url", "").strip()
        source_platform = request.form.get("source_platform", "Direct").strip()
        name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        skills = request.form.get("skills", "").strip()
        location = request.form.get("location", "").strip()
        experience = request.form.get("experience_years", "0").strip()
        education = request.form.get("education", "").strip()
        status = request.form.get("status", "Available").strip()

        if not name or not email or "@" not in email:
            flash("Enter a name and valid email address.", "error")
            return redirect(url_for("add_candidate"))

        if not valid_profile_url(profile_url):
           flash("Enter a valid profile URL starting with http:// or https://.", "error")
           return redirect(url_for("add_candidate"))

        try:
            experience = float(experience)
            if experience < 0:
                raise ValueError
        except ValueError:
            flash("Enter valid experience (0 or more).", "error")
            return redirect(url_for("add_candidate"))


        db = get_db()

        try:
            db.execute("""
            INSERT INTO candidates
(
    full_name, email, phone, skills, location,
    source_platform, profile_url, experience_years, education,
    status, created_at
)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
""", (
    name, email, phone, skills, location,
    source_platform, profile_url, experience, education,
    status, date.today().isoformat()
))

            db.commit()
            flash("Candidate added successfully!", "success")
            return redirect(url_for("candidates"))

        except sqlite3.IntegrityError:
            db.rollback()
            flash("This email already exists.", "error")
            return redirect(url_for("add_candidate"))

        finally:
            db.close()

    return render_template("candidate_form.html")


@app.route(
    "/candidates/<int:candidate_id>/delete",
    methods=["POST"]
)
@roles_required("admin", "hr")
def delete_candidate(candidate_id):
    db = get_db()

    try:
        application_rows = db.execute("""
            SELECT id
            FROM applications
            WHERE candidate_id = ?
        """, (candidate_id,)).fetchall()

        application_ids = [row["id"] for row in application_rows]

        for application_id in application_ids:
            db.execute("""
                DELETE FROM interviews
                WHERE application_id = ?
            """, (application_id,))

        db.execute("""
            DELETE FROM applications
            WHERE candidate_id = ?
        """, (candidate_id,))

        result = db.execute("""
            DELETE FROM candidates
            WHERE id = ?
        """, (candidate_id,))

        db.commit()

        if result.rowcount:
            flash(
                "Candidate and linked applications/interviews deleted.",
                "success"
            )
        else:
            flash("Candidate not found.", "error")

    except sqlite3.Error:
        db.rollback()
        flash(
            "Could not delete this candidate. No records were changed.",
            "error"
        )

    finally:
        db.close()

    return redirect(url_for("candidates"))


# --------------------------------------------------
# JOBS
# --------------------------------------------------

@app.route("/jobs")
@roles_required("admin", "hr")
def jobs():
    db = get_db()

    rows = db.execute("""
        SELECT * FROM jobs
        ORDER BY id DESC
    """).fetchall()

    db.close()

    return render_template("jobs.html", jobs=rows)


@app.route("/jobs/new", methods=["GET", "POST"])
@roles_required("admin", "hr")
def add_job():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        skills = request.form.get("required_skills", "").strip()
        location = request.form.get("location", "").strip()

        try:
            experience = float(
                request.form.get("required_experience", "0")
            )
            if experience < 0:
                raise ValueError
        except ValueError:
            flash("Enter valid experience (0 or more).", "error")
            return redirect(url_for("add_job"))

        if not title or not skills:
            flash(
                "Job title and required skills are compulsory.",
                "error"
            )
            return redirect(url_for("add_job"))

        db = get_db()

        db.execute("""
            INSERT INTO jobs
            (title, description, required_skills, location,
             required_experience, status, created_at)
            VALUES (?, ?, ?, ?, ?, 'Open', ?)
        """, (
            title,
            description,
            skills,
            location,
            experience,
            date.today().isoformat()
        ))

        db.commit()
        db.close()

        flash("Job added successfully!", "success")
        return redirect(url_for("jobs"))

    return render_template("job_form.html")


@app.route("/jobs/<int:job_id>/edit", methods=["GET", "POST"])
@roles_required("admin", "hr")
def edit_job(job_id):
    db = get_db()

    job = db.execute(
        "SELECT * FROM jobs WHERE id = ?",
        (job_id,)
    ).fetchone()

    if not job:
        db.close()
        flash("Job not found.", "error")
        return redirect(url_for("jobs"))

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        skills = request.form.get("required_skills", "").strip()
        location = request.form.get("location", "").strip()

        try:
            experience = float(
                request.form.get("required_experience", "0")
            )
            if experience < 0:
                raise ValueError
        except ValueError:
            db.close()
            flash("Enter valid experience (0 or more).", "error")
            return redirect(url_for("edit_job", job_id=job_id))

        if not title or not skills:
            db.close()
            flash(
                "Job title and required skills are compulsory.",
                "error"
            )
            return redirect(url_for("edit_job", job_id=job_id))

        db.execute("""
            UPDATE jobs
            SET title = ?,
                description = ?,
                required_skills = ?,
                location = ?,
                required_experience = ?
            WHERE id = ?
        """, (
            title,
            description,
            skills,
            location,
            experience,
            job_id
        ))

        db.commit()
        db.close()

        flash("Job updated successfully!", "success")
        return redirect(url_for("jobs"))

    db.close()

    return render_template("job_form.html", job=job)


@app.route("/jobs/<int:job_id>/toggle", methods=["POST"])
@roles_required("admin", "hr")
def toggle_job(job_id):
    db = get_db()

    job = db.execute(
        "SELECT status FROM jobs WHERE id = ?",
        (job_id,)
    ).fetchone()

    if job:
        new_status = "Closed" if job["status"] == "Open" else "Open"

        db.execute(
            "UPDATE jobs SET status = ? WHERE id = ?",
            (new_status, job_id)
        )

        db.commit()
        flash(f"Job status changed to {new_status}.", "success")
    else:
        flash("Job not found.", "error")

    db.close()

    return redirect(url_for("jobs"))


@app.route("/jobs/<int:job_id>/delete", methods=["POST"])
@roles_required("admin", "hr")
def delete_job(job_id):
    db = get_db()

    try:
        application_rows = db.execute("""
            SELECT id
            FROM applications
            WHERE job_id = ?
        """, (job_id,)).fetchall()

        application_ids = [row["id"] for row in application_rows]

        for application_id in application_ids:
            db.execute("""
                DELETE FROM interviews
                WHERE application_id = ?
            """, (application_id,))

        db.execute("""
            DELETE FROM applications
            WHERE job_id = ?
        """, (job_id,))

        result = db.execute("""
            DELETE FROM jobs
            WHERE id = ?
        """, (job_id,))

        db.commit()

        if result.rowcount:
            flash(
                "Job and linked applications/interviews deleted.",
                "success"
            )
        else:
            flash("Job not found.", "error")

    except sqlite3.Error:
        db.rollback()
        flash("Could not delete this job. No records were changed.", "error")

    finally:
        db.close()

    return redirect(url_for("jobs"))


# --------------------------------------------------
# APPLICATIONS
# --------------------------------------------------

def calculate_skill_match(candidate_skills, required_skills):
    candidate_set = {
        skill.strip().lower()
        for skill in (candidate_skills or "").split(",")
        if skill.strip()
    }

    required_set = {
        skill.strip().lower()
        for skill in (required_skills or "").split(",")
        if skill.strip()
    }

    if not required_set:
        return 0

    matched = candidate_set.intersection(required_set)
    return round((len(matched) / len(required_set)) * 100)


@app.route("/applications")
@roles_required("admin", "hr")
def applications():
    db = get_db()

    rows = db.execute("""
        SELECT
            a.id,
            a.stage,
            a.applied_at,
            a.notes,
            c.full_name,
            c.skills AS candidate_skills,
            j.title,
            j.required_skills
        FROM applications a
        JOIN candidates c ON a.candidate_id = c.id
        JOIN jobs j ON a.job_id = j.id
        ORDER BY a.id DESC
    """).fetchall()

    applications_list = []

    for row in rows:
        application = dict(row)
        application["skill_match"] = calculate_skill_match(
            row["candidate_skills"],
            row["required_skills"]
        )
        applications_list.append(application)

    db.close()

    return render_template(
        "applications.html",
        applications=applications_list
    )


@app.route("/applications/new", methods=["GET", "POST"])
@roles_required("admin", "hr")
def add_application():
    db = get_db()

    if request.method == "POST":
        candidate_id = request.form.get("candidate_id")
        job_id = request.form.get("job_id")
        notes = request.form.get("notes", "").strip()

        candidate = db.execute("""
            SELECT id FROM candidates
            WHERE id = ?
        """, (candidate_id,)).fetchone()

        job = db.execute("""
            SELECT id FROM jobs
            WHERE id = ? AND status = 'Open'
        """, (job_id,)).fetchone()

        if not candidate or not job:
            db.close()
            flash("Please select a valid candidate and open job.", "error")
            return redirect(url_for("add_application"))

        try:
            db.execute("""
                INSERT INTO applications
                (candidate_id, job_id, stage, applied_at, notes)
                VALUES (?, ?, 'New', ?, ?)
            """, (
                candidate_id,
                job_id,
                date.today().isoformat(),
                notes
            ))

            db.commit()
            db.close()

            flash("Application added successfully!", "success")
            return redirect(url_for("applications"))

        except sqlite3.IntegrityError:
            db.rollback()
            flash(
                "This candidate has already applied for this job.",
                "error"
            )

    candidates_list = db.execute("""
        SELECT id, full_name, email
        FROM candidates
        ORDER BY full_name
    """).fetchall()

    jobs_list = db.execute("""
        SELECT id, title, location
        FROM jobs
        WHERE status = 'Open'
        ORDER BY title
    """).fetchall()

    db.close()

    return render_template(
        "application_form.html",
        candidates=candidates_list,
        jobs=jobs_list
    )


@app.route(
    "/applications/<int:application_id>/edit",
    methods=["GET", "POST"]
)
@roles_required("admin", "hr")
def edit_application(application_id):
    db = get_db()

    application = db.execute("""
        SELECT *
        FROM applications
        WHERE id = ?
    """, (application_id,)).fetchone()

    if not application:
        db.close()
        flash("Application not found.", "error")
        return redirect(url_for("applications"))

    if request.method == "POST":
        candidate_id = request.form.get("candidate_id", "").strip()
        job_id = request.form.get("job_id", "").strip()
        applied_at = request.form.get("applied_at", "").strip()
        notes = request.form.get("notes", "").strip()

        candidate = db.execute("""
            SELECT id
            FROM candidates
            WHERE id = ?
        """, (candidate_id,)).fetchone()

        # Existing applications may keep a job that has since closed.
        job = db.execute("""
            SELECT id
            FROM jobs
            WHERE id = ?
        """, (job_id,)).fetchone()

        try:
            date.fromisoformat(applied_at)
        except ValueError:
            db.close()
            flash("Please enter a valid application date.", "error")
            return redirect(url_for(
                "edit_application",
                application_id=application_id
            ))

        if not candidate or not job:
            db.close()
            flash("Please select a valid candidate and job.", "error")
            return redirect(url_for(
                "edit_application",
                application_id=application_id
            ))

        try:
            db.execute("""
                UPDATE applications
                SET candidate_id = ?,
                    job_id = ?,
                    applied_at = ?,
                    notes = ?
                WHERE id = ?
            """, (
                candidate_id,
                job_id,
                applied_at,
                notes,
                application_id
            ))

            db.commit()
            db.close()

            flash("Application updated successfully!", "success")
            return redirect(url_for("applications"))

        except sqlite3.IntegrityError:
            db.rollback()
            db.close()
            flash(
                "This candidate already has an application for that job.",
                "error"
            )
            return redirect(url_for(
                "edit_application",
                application_id=application_id
            ))

    candidates_list = db.execute("""
        SELECT id, full_name, email
        FROM candidates
        ORDER BY full_name
    """).fetchall()

    jobs_list = db.execute("""
        SELECT id, title, location, status
        FROM jobs
        ORDER BY title
    """).fetchall()

    db.close()

    return render_template(
        "application_edit.html",
        application=application,
        candidates=candidates_list,
        jobs=jobs_list
    )


@app.route(
    "/applications/<int:application_id>/stage",
    methods=["POST"]
)
@roles_required("admin", "hr")
def update_application_stage(application_id):
    allowed_stages = {
        "New",
        "Screened",
        "Submitted",
        "Client Review",
        "Interview",
        "Selected",
        "Rejected",
        "On Hold",
        "Joined",
        "Closed"
    }

    stage = request.form.get("stage", "")

    if stage not in allowed_stages:
        flash("Invalid application stage.", "error")
        return redirect(url_for("applications"))

    db = get_db()

    result = db.execute("""
        UPDATE applications
        SET stage = ?
        WHERE id = ?
    """, (stage, application_id))

    db.commit()
    db.close()

    if result.rowcount:
        flash("Application stage updated!", "success")
    else:
        flash("Application not found.", "error")

    return redirect(url_for("applications"))


@app.route(
    "/applications/<int:application_id>/delete",
    methods=["POST"]
)
@roles_required("admin", "hr")
def delete_application(application_id):
    db = get_db()

    try:
        db.execute("""
            DELETE FROM interviews
            WHERE application_id = ?
        """, (application_id,))

        result = db.execute("""
            DELETE FROM applications
            WHERE id = ?
        """, (application_id,))

        db.commit()

        if result.rowcount:
            flash("Application and its linked interviews deleted.", "success")
        else:
            flash("Application not found.", "error")

    except sqlite3.Error:
        db.rollback()
        flash("Could not delete this application.", "error")

    finally:
        db.close()

    return redirect(url_for("applications"))

# --------------------------------------------------
# INTERVIEWS
# --------------------------------------------------

@app.route("/interviews")
@roles_required("admin", "hr")
def interviews():
    db = get_db()

    rows = db.execute("""
        SELECT
            i.id,
            i.interview_date,
            i.interview_time,
            i.mode,
            i.status,
            i.notes,
            i.interviewer_name,
            i.interview_round,
            i.feedback,
            c.full_name,
            j.title
        FROM interviews i
        JOIN applications a ON i.application_id = a.id
        JOIN candidates c ON a.candidate_id = c.id
        JOIN jobs j ON a.job_id = j.id
        ORDER BY i.interview_date DESC, i.interview_time DESC
    """).fetchall()

    db.close()

    return render_template("interviews.html", interviews=rows)


@app.route("/interviews/new", methods=["GET", "POST"])
@roles_required("admin", "hr")
def add_interview():
    db = get_db()

    if request.method == "POST":
        application_id = request.form.get("application_id")
        interview_date = request.form.get("interview_date", "")
        interview_time = request.form.get("interview_time", "")
        mode = request.form.get("mode", "Online")
        interviewer_name = request.form.get("interviewer_name", "").strip()
        interview_round = request.form.get("interview_round", "").strip()
        feedback = request.form.get("feedback", "").strip()
        notes = request.form.get("notes", "").strip()

        application = db.execute("""
            SELECT id FROM applications
            WHERE id = ?
        """, (application_id,)).fetchone()

        if not application:
            db.close()
            flash("Please select a valid application.", "error")
            return redirect(url_for("add_interview"))

        if not interview_date or not interview_time:
            db.close()
            flash("Date and time are required.", "error")
            return redirect(url_for("add_interview"))

        try:
            selected_date = date.fromisoformat(interview_date)
        except ValueError:
            db.close()
            flash("Please enter a valid interview date.", "error")
            return redirect(url_for("add_interview"))

        if selected_date < date.today():
            db.close()
            flash("Interview date cannot be in the past.", "error")
            return redirect(url_for("add_interview"))

        try:
            datetime.strptime(interview_time, "%H:%M")
        except ValueError:
            db.close()
            flash("Please enter a valid interview time.", "error")
            return redirect(url_for("add_interview"))

        if mode not in {"Online", "Offline"}:
            db.close()
            flash("Please select a valid interview mode.", "error")
            return redirect(url_for("add_interview"))

        db.execute("""
            INSERT INTO interviews
            (application_id, interview_date, interview_time,
             mode, status, notes, interviewer_name,
             interview_round, feedback)
            VALUES (?, ?, ?, ?, 'Scheduled', ?, ?, ?, ?)
        """, (
            application_id,
            interview_date,
            interview_time,
            mode,
            notes,
            interviewer_name,
            interview_round,
            feedback
        ))

        db.commit()
        db.close()

        flash("Interview scheduled successfully!", "success")
        return redirect(url_for("interviews"))

    applications_list = db.execute("""
        SELECT
            a.id,
            c.full_name,
            j.title
        FROM applications a
        JOIN candidates c ON a.candidate_id = c.id
        JOIN jobs j ON a.job_id = j.id
        WHERE a.stage NOT IN ('Rejected', 'Selected')
        ORDER BY c.full_name
    """).fetchall()

    db.close()

    return render_template(
        "interview_form.html",
        applications=applications_list
    )


@app.route(
    "/interviews/<int:interview_id>/edit",
    methods=["GET", "POST"]
)
@roles_required("admin", "hr")
def edit_interview(interview_id):
    db = get_db()

    interview = db.execute("""
        SELECT
            i.*,
            c.full_name,
            j.title
        FROM interviews i
        JOIN applications a ON i.application_id = a.id
        JOIN candidates c ON a.candidate_id = c.id
        JOIN jobs j ON a.job_id = j.id
        WHERE i.id = ?
    """, (interview_id,)).fetchone()

    if not interview:
        db.close()
        flash("Interview not found.", "error")
        return redirect(url_for("interviews"))

    if request.method == "POST":
        interview_date = request.form.get("interview_date", "")
        interview_time = request.form.get("interview_time", "")
        mode = request.form.get("mode", "Online")
        interviewer_name = request.form.get("interviewer_name", "").strip()
        interview_round = request.form.get("interview_round", "").strip()
        feedback = request.form.get("feedback", "").strip()
        notes = request.form.get("notes", "").strip()

        if not interview_date or not interview_time:
            db.close()
            flash("Date and time are required.", "error")
            return redirect(url_for(
                "edit_interview",
                interview_id=interview_id
            ))

        try:
            date.fromisoformat(interview_date)
            datetime.strptime(interview_time, "%H:%M")
        except ValueError:
            db.close()
            flash("Please enter a valid date and time.", "error")
            return redirect(url_for(
                "edit_interview",
                interview_id=interview_id
            ))

        if mode not in {"Online", "Offline"}:
            db.close()
            flash("Please select a valid interview mode.", "error")
            return redirect(url_for(
                "edit_interview",
                interview_id=interview_id
            ))

        db.execute("""
            UPDATE interviews
            SET interview_date = ?,
                interview_time = ?,
                mode = ?,
                interviewer_name = ?,
                interview_round = ?,
                feedback = ?,
                notes = ?
            WHERE id = ?
        """, (
            interview_date,
            interview_time,
            mode,
            interviewer_name,
            interview_round,
            feedback,
            notes,
            interview_id
        ))

        db.commit()
        db.close()

        flash("Interview details updated successfully!", "success")
        return redirect(url_for("interviews"))

    applications_list = db.execute("""
        SELECT
            a.id,
            c.full_name,
            j.title
        FROM applications a
        JOIN candidates c ON a.candidate_id = c.id
        JOIN jobs j ON a.job_id = j.id
        WHERE a.stage NOT IN ('Rejected', 'Selected')
           OR a.id = ?
        ORDER BY c.full_name
    """, (interview["application_id"],)).fetchall()

    db.close()

    return render_template(
        "interview_form.html",
        interview=interview,
        applications=applications_list
    )


@app.route(
    "/interviews/<int:interview_id>/status",
    methods=["POST"]
)
@roles_required("admin", "hr")
def update_interview_status(interview_id):
    allowed_statuses = {"Scheduled", "Completed", "Cancelled"}
    status = request.form.get("status", "")

    if status not in allowed_statuses:
        flash("Invalid interview status.", "error")
        return redirect(url_for("interviews"))

    db = get_db()

    result = db.execute("""
        UPDATE interviews
        SET status = ?
        WHERE id = ?
    """, (status, interview_id))

    db.commit()
    db.close()

    if result.rowcount:
        flash("Interview status updated!", "success")
    else:
        flash("Interview not found.", "error")

    return redirect(url_for("interviews"))


@app.route(
    "/interviews/<int:interview_id>/delete",
    methods=["POST"]
)
@roles_required("admin", "hr")
def delete_interview(interview_id):
    db = get_db()

    try:
        result = db.execute("""
            DELETE FROM interviews
            WHERE id = ?
        """, (interview_id,))

        db.commit()

        if result.rowcount:
            flash("Interview deleted.", "success")
        else:
            flash("Interview not found.", "error")

    except sqlite3.Error:
        db.rollback()
        flash("Could not delete this interview.", "error")

    finally:
        db.close()

    return redirect(url_for("interviews"))


if __name__ == "__main__":
    init_db()
    app.run(debug=True)