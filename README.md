
# TalentBridge – Recruitment CRM

A web-based Recruitment Customer Relationship Management (CRM) system developed using Python Flask and SQLite to simplify and organize recruitment operations.

## Overview

TalentBridge is designed to help recruitment teams manage candidates, job openings, applications, interviews, and vendor submissions through a centralized dashboard.

The application includes role-based access, candidate management, application tracking, interview scheduling, and recruitment workflow monitoring.

## Key Features

- **Dashboard:** Recruitment statistics and application pipeline overview.
- **Candidate Management:** Add, view, edit, search, and manage candidate profiles.
- **Resume Management:** Upload and view candidate PDF resumes.
- **Job Management:** Create, update, and manage job openings.
- **Application Tracking:** Track candidate applications and skill matching.
- **Interview Management:** Schedule and manage interviews.
- **Vendor Portal:** Submit candidates for open job positions.
- **Role-Based Login:** Separate access for Admin, HR, and Vendor roles.
- **IVR Demo:** Recruitment communication workflow demonstration.
- **WhatsApp Demo:** Recruitment communication interface demonstration.
- **Security:** Password hashing, CSRF protection, session management, and environment-based secret configuration.

## Technology Stack

| Category | Technologies |
|---|---|
| Backend | Python, Flask |
| Frontend | HTML, CSS, JavaScript |
| Database | SQLite |
| Security | Werkzeug, Flask-WTF |
| Version Control | Git, GitHub |

## Project Structure

```text
RecruitmentCRM/
├── app.py
├── database.py
├── create_admin.py
├── resume_parser.py
├── requirements.txt
├── README.md
├── templates/
├── static/
├── data/
└── uploads/
```

## Installation and Setup

1. Clone the repository:

   `git clone YOUR_GITHUB_REPOSITORY_URL`

2. Navigate into the project folder:

   `cd RecruitmentCRM`

3. Create a virtual environment:

   `python -m venv .venv`

4. Activate it on Windows:

   `.venv\Scripts\activate`

5. Install dependencies:

   `pip install -r requirements.txt`

6. Configure the environment variable `TALENTBRIDGE_SECRET_KEY` with a secure random value.

7. Create the administrator account:

   `python create_admin.py`

8. Start the application:

   `python app.py`

9. Open in your browser:

   `http://127.0.0.1:5000`

## Security & Privacy

- Database files and uploaded resumes are excluded from version control.
- Secret keys are configured through environment variables.
- Passwords are stored as secure password hashes.
- CSRF protection is enabled.

## Project Status

Developed as a practical recruitment management application. The current version runs locally and demonstrates core recruitment workflows.

## Author

**Mariya Merchant**
