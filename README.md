# ElderCare

ElderCare is an academic graduation project: a Flutter mobile app (Android first, Arabic and English) with a FastAPI backend and PostgreSQL. It helps elderly patients, doctors, and physiotherapists coordinate medications, rehabilitation, and care instructions.

> **Safety boundary:** demo accounts and synthetic data only. This academic prototype is not approved for real clinical use.

## Repository layout

```
backend/            FastAPI app, Alembic migrations, tests
mobile/             Flutter app and tests
scripts/            helper scripts (seed, import, backup/restore)
.github/workflows/  CI
```

## Requirements

- Python 3.12+
- PostgreSQL 17 (local installation; Docker is optional, see `docker-compose.yml`)
- Flutter stable (3.50.x) with the Android SDK and an emulator or Android phone

## Setup (Windows PowerShell; macOS/Linux commands are similar)

### 1. Database (once)

Create a dedicated role and database as the `postgres` superuser (`psql -U postgres -h localhost`):

```sql
CREATE ROLE eldercare LOGIN PASSWORD '<choose-a-password>' NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE DATABASE eldercare OWNER eldercare ENCODING 'UTF8' TEMPLATE template0;
REVOKE ALL ON DATABASE eldercare FROM PUBLIC;
```

Copy `.env.example` to `.env` (repository root) and put the password into `DATABASE_URL`.
`.env` is ignored by Git and must never be committed.

### 2. Backend

```powershell
cd backend
py -3.12 -m venv .venv
.venv\Scriptsctivate
pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Check: <http://127.0.0.1:8000/api/v1/health> returns `{"status":"ok","database":"ok",...}`; API docs at <http://127.0.0.1:8000/docs>.

Tests and lint (from `backend/`):

```powershell
ruff check .
ruff format --check .
pytest
```

### 3. Mobile app

```powershell
cd mobile
flutter pub get        # also generates the localization code from lib/l10n/*.arb
flutter analyze
flutter test
flutter run            # with the emulator running and the backend started
```

The app calls `http://10.0.2.2:8000/api/v1` by default (the emulator's address for the host computer).
For a physical phone on the same Wi-Fi, pass the computer's address:
`flutter run --dart-define=API_BASE_URL=http://<computer-ip>:8000/api/v1`.

## CI

GitHub Actions (`.github/workflows/ci.yml`) runs on every pull request: backend `ruff check`, `ruff format --check`, Alembic migrations, and `pytest` against a PostgreSQL 17 service container; mobile `flutter analyze` and `flutter test`. External AI services are never called in CI.

## Rules

- Never commit secrets, `.env` files, API keys, real recordings, or real patient data.
- All changes reach `main` through pull requests with green CI.
