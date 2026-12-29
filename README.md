# KMGS Lost & Found

> **One Platform. Every Campus. Every Lost Item.**

A centralized, cross-campus Lost & Found Management System built for **Kanha Makhan Group of Schools (KMGS)** using **FastAPI**, **SQLAlchemy 2.x**, **Alembic**, **Jinja2**, **HTML5**, **CSS3**, and progressive **Vanilla JavaScript** (no React or frontend frameworks).

## Features

- **Dynamic Multi-Branch Network**: Seeded with the 8 official KMGS campuses (`KMPS Mathura`, `KMPS Vrindavan`, `KMMS Mathura`, `KMKP Mathura`, `KMPS Township`, `KMPS Kosi`, `KMPS Jaigurudev`, `KMMS Vrindavan`). Super Admins can add, edit, deactivate, and reactivate branches dynamically without hard-coding.
- **Cross-Branch Search**: Search approved found items across all KMGS campuses or filter by branch, category, color, brand, and date range with sorting and pagination.
- **SmartMatch Engine (`app/services/matching_service.py`)**: Modular rule-based scoring engine (category, color, brand, branch, location, date proximity, description similarity) that automatically matches lost and found reports across all branches and notifies owners.
- **Privacy Protection**: Sensitive categories (`Mobile Phone`, `Electronics`, `ID Card`, `Wallet`, `Jewellery`) automatically conceal identifying details and photos publicly while requiring private verification questions during claims.
- **Claim Verification & Physical Handover**: Full lifecycle (`PENDING_REVIEW` -> `PUBLISHED` -> `CLAIMED` / `UNDER_VERIFICATION` -> `READY_FOR_COLLECTION` -> `RETURNED`), supporting Approve, Reject, Request More Info, and physical handover recording.
- **Role-Based Access Control (RBAC)**: `STUDENT`, `PARENT`, `TEACHER`, `BRANCH_ADMIN` (branch-scoped), and `SUPER_ADMIN` (organization-wide). Self-registration strictly disallows admin roles.
- **QR Code Integration**: Every item gets a unique `KMGS-LF-YYYY-NNNNNN` code and printable QR tag (`/items/{item_code}/qr`, `/items/{item_code}/sticker`), plus branch Found-Item Station QR codes (`/admin/branches/{id}/qr`).
- **Analytics & Audit Trail**: HTML/CSS analytics charts (branch breakdown, top categories, top locations, monthly trends, return rate, claim approval rate, average return time) and immutable audit logging.

## Architecture & Project Structure

```text
LostnFound/
├── app/
│   ├── main.py                 # FastAPI app, static/upload mounts, error handlers
│   ├── seed.py                 # Idempotent seed script (branches, categories, demo users)
│   ├── core/                   # Config, DB session, Argon2/CSRF/cookie security, storage, rate limiter
│   ├── models/                 # SQLAlchemy 2.x models & indexes
│   ├── schemas/                # Pydantic v2 schemas
│   ├── repositories/           # Query & pagination layer
│   ├── services/               # Auth, branches, categories, items, claims, SmartMatch, QR, analytics
│   ├── api/                    # Server-rendered web routes + /api/v1 JSON endpoints
│   ├── templates/              # Jinja2 templates (base, home, auth, dashboard, items, claims, admin, errors)
│   └── static/                 # Custom CSS3 (main, dashboard, forms, responsive) & Vanilla JS
├── alembic/                    # Database migrations
├── tests/                      # Pytest integration suite
├── uploads/                    # Local image upload storage
├── .env.example
├── .gitignore
├── requirements.txt
├── Dockerfile
└── docker-compose.yml
```

## Installation & Local Setup

1. Create and activate a virtual environment, then install dependencies:

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

2. Configure environment variables:

```bash
copy .env.example .env
```

- Set `DATABASE_URL` to your PostgreSQL connection string (e.g. `postgresql+psycopg://kmgs_user:kmgs_pass@localhost:5432/kmgs_lost_found`), or keep the SQLite fallback (`sqlite:///./kmgs_lost_found.db`) when running locally without PostgreSQL installed.

3. Run database migrations:

```bash
alembic upgrade head
```

4. Seed initial branches, categories, and demo accounts:

```bash
python -m app.seed
```

5. Run the development server:

```bash
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000` for the web portal, `/docs` for Swagger API docs, and `/redoc` for ReDoc.

## Running with Docker (FastAPI + PostgreSQL)

```bash
docker compose up --build
```

## Running Tests

```bash
pytest -v
```

## Demo Credentials (Development/Evaluation Only)

All seeded demo accounts use password `DemoPassword123!` (change or disable before any production deployment):

| Role | Email |
| :--- | :--- |
| Super Admin | `superadmin@kmgs-demo.edu` |
| Branch Admin (KMPS Vrindavan) | `admin.vrindavan@kmgs-demo.edu` |
| Branch Admin (KMPS Mathura) | `admin.mathura@kmgs-demo.edu` |
| Teacher | `teacher@kmgs-demo.edu` |
| Student | `student@kmgs-demo.edu` |
| Parent | `parent@kmgs-demo.edu` |

## Security Notes

- Passwords hashed with Argon2id (`argon2-cffi`).
- Signed `HttpOnly` session cookies (`itsdangerous`) + double-submit signed CSRF tokens on all HTML forms.
- Rate limiting on `/login` and `/register`.
- Strict image upload validation (extension, MIME type, 5 MB limit, Pillow binary verification, UUID filenames).
- Sensitive item details and private student IDs are concealed from public pages.
- Soft deactivation for branches and users preserves historical records.

## Future Improvements

- Replace or augment `services/matching_service.py` with PostgreSQL full-text search, `pgvector` embeddings, and image similarity.
- Swap `LocalStorageBackend` in `app/core/storage.py` for an S3-compatible object store.
- Integrate school ERP SSO / WhatsApp or SMS gateway notifications.
