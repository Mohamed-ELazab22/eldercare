# ElderCare backend

FastAPI application, Alembic migrations, tests and command-line tools. Python 3.12+, PostgreSQL 17.
Settings come from the `.env` file in the repository root (see `../.env.example`).

## Layout

```
app/
  main.py          application factory and routers (/api/v1)
  core/            settings, database, security, access policy (access.py), audit, rate limits,
                   request-size guard, clock, error format
  modules/         one folder per domain: auth, profiles, account, care, patients, records,
                   medications, scheduling, safety, rehab, instructions, notifications, dashboard,
                   health; each has router -> service -> models
  adapters/        storage, language model (none / fake / Gemini), speech (none / fake / Whisper)
  *.py             command-line tools, run with python -m app.<name> (listed below)
migrations/        Alembic migrations 0001-0010
data/              egypt_brands.csv: the 45-product demonstration brand list (team-verified)
tests/             pytest suite; tests/data and tests/fixtures hold synthetic test data only
```

## Run

```powershell
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"          # add ,voice for voice instructions (PyTorch, large)
alembic upgrade head
python -m app.seed_demo
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Health: <http://127.0.0.1:8000/api/v1/health>. Interactive API docs: <http://127.0.0.1:8000/docs>
(log in with `POST /api/v1/auth/login`, click **Authorize**, paste the `access_token`). Access
tokens last 15 minutes; `POST /api/v1/auth/refresh` gives a new pair. Login is limited to 5 and
registration to 3 attempts per minute per IP address.

Run Alembic one step at a time with an explicit target (for example `alembic downgrade 0009`),
never chained with other commands: the development database is also the test database.

## Medication catalog (needed for medications and the safety check)

1. Download `ddinter_downloads_code_A.csv` and the files for B, D, H, L, P, R and V from
   <https://ddinter.scbdd.com/download/> into a folder **outside** the repository, keeping their names.
2. Import them, then the brand list:
   ```powershell
   python -m app.import_ddinter --dir D:\ElderCare-Data\ddinter --retrieved 2026-12-18
   python -m app.import_catalog
   ```
   `import_ddinter` stores the interaction pairs and one generic catalog entry per DDInter drug
   (about 18 s). `import_catalog` reads `data/egypt_brands.csv`; its ingredient names must be
   DDInter names. The DDInter files are licensed CC BY-NC-SA 4.0 and are never committed; CI uses
   the invented fixture in `tests/fixtures/ddinter_synthetic/`.

## Demo data

All synthetic. Each command adds nothing that is already there and refuses `ENVIRONMENT=production`.

| Command | Adds |
|---|---|
| `python -m app.seed_demo` | 3 patients, 2 doctors, 2 physiotherapists (`@eldercare.example`, password `SEED_DEMO_PASSWORD`) |
| `python -m app.seed_records` | 90 days of vital signs, history, a diagnosis, an allergy and a generated PDF for patient1 |
| `python -m app.seed_medications` | patient1: Glucophage and Marevan from doctor1, a shared reminder (Vitamin D) and a private one; patient2: Concor; 10 days of answers. Needs the catalog imports |
| `python -m app.seed_rehab` | doctor2 – patient1 link with the rehabilitation scope, a referral to physio1 (consented, accepted), a plan with 3 exercises, a week of answers (two painful) |
| `python -m app.seed_story` | the whole demo story: the three above plus one approved instruction from doctor2 with its notification, food and mind-game days for patient1, and patient4 and patient5 linked with doctor2 for the follow-up section (M14) |

Doctors see seeded data only after linking with the patient and getting the matching scope
(`seed_rehab` is the one seed that creates a link).

## API overview

All routes are under `/api/v1`; the full list is in `/docs`.

- **Care relationships:** `POST /invitations` creates a code; the other side uses
  `/invitations/preview`, `/accept` or `/reject` (10 code entries per minute per user). The patient
  sets scopes with `PUT /relationships/{id}/consents`; either side ends it with
  `POST /relationships/{id}/terminate`.
- **Medical records** under `/patients/{patient_id}/`: `history`, `diagnoses`, `allergies`, `vitals`,
  `documents`. Documents are PDF, JPEG or PNG, at most 10 MB and 50 per patient, typed by content.
  Download with `GET /documents/{id}/download`. Vital-sign limits catch typing mistakes; they are
  not clinical limits. History, diagnoses and allergies are never deleted; only the author edits.
- **Medications:** `/patients/{id}/medications` (doctor-managed; only the prescriber edits or stops),
  `/personal-reminders` (the patient's own; never prescriptions), `GET /me/occurrences` (doses with
  `taken` / `skipped` / `due` / `not_recorded`), `POST /adherence/medications` (idempotent through
  `client_operation_id`; a second, different answer gets 409), `GET /patients/{id}/adherence`.
  Each schedule change starts a new schedule version, so past doses never change.
- **Safety check:** `GET /catalog/search`, `POST /patients/{id}/safety-checks`,
  `POST .../safety-checks/{id}/decision` (a Major finding needs a reason to proceed). A new
  medication needs a proceeded check that is at most 30 minutes old and still matches the
  patient's medicines (otherwise 409 `safety_check_stale`). Uncovered pairs are listed as gaps;
  nothing is ever called safe.
- **Rehabilitation:** referrals with an explicit state machine, document shares, versioned plans and
  exercises, exercise answers, append-only progress reports and comments.
- **Instructions:** plain text, or `POST /patients/{id}/instructions/voice` (M4A, at most 5 minutes
  and 25 MB). The draft is made in the background (poll `GET /instructions/{id}/voice`) and is
  visible only to its author until approved. Audio is deleted 30 days after approval or rejection.
- **Notifications and dashboards:** `/notifications` (no text is stored), `/dashboard/doctor`,
  `/dashboard/physiotherapist`, `/patients/{id}/progress`, `/referrals/{id}/progress`.

Every sensitive route goes through `app/core/access.py`; denials return 403 and are written to the
append-only audit log (the database rejects UPDATE and DELETE on it).

## AI settings

- `LLM_PROVIDER=none` (default) hides every AI step. `gemini` needs `GEMINI_API_KEY`. `fake` is for
  tests only and refused in production.
- `AI_WARNING_ENABLED` gates the "AI warning, unverified" for uncovered pairs.
- `ASR_PROVIDER=whisper` turns on voice instructions (install with `pip install -e ".[voice]"`);
  otherwise the voice upload answers 503 and the doctor writes plain text.
- Only medicine names, or a transcript with the patient's name replaced by `[PATIENT]`, are sent to
  the language model. Audio never leaves the backend computer.

## Command-line tools

| Command | Purpose |
|---|---|
| `python -m app.audit_tail [-n 50]` | Print the latest audit entries (no medical content) |
| `python -m app.approve_clinician --list` / `<email>` | List doctor and physiotherapist accounts waiting for approval / approve one (audited); both print the name and the syndicate registration number given at sign-up. A new clinician has no patient access until approved (ADR-042); approval does not verify qualifications, and the number is not checked against any registry |
| `python -m app.dev_reset --confirm-delete-demo-activity` | Delete all demo activity (users and catalog stay); local database only |
| `python -m app.demo_denied_access` | With the server running: an unlinked doctor requests a patient's profile and gets 403, then the audit entry is printed |
| `python -m app.purge_voice_audio` | Delete voice audio older than 30 days after approval or rejection |
| `python -m app.eval_safety --data <folder>` | Evaluate name matching, a local pair set and (with a provider) the AI-warning sample |
| `python -m app.eval_voice --out <folder>` | Run the synthetic voice-draft faithfulness checklist (needs a real provider) |
| `python -m app.backup_db backup --out <folder>` | Back up the database (`database.dump`), stored files (`files.zip`) and a `manifest.json` |
| `python -m app.backup_db restore --from <backup> --database <empty db> --files-to <new folder> --confirm-restore` | Restore into an existing empty database and compare every table with the manifest |
| `python -m app.lan_cert ca|server --dir <folder>` | Make the demo certificate authority and server certificate (see the root README) |

Give `--pg-bin <folder>` to `backup_db` when `pg_dump` and `pg_restore` are not on PATH. Restore
refuses the database in `DATABASE_URL`, any database that already has tables, and an existing files
folder. The database password goes to the tools only through `PGPASSWORD`.

## Tests

```powershell
ruff check .
ruff format --check .
pytest
```

Tests use the database in `DATABASE_URL` but run each test in a transaction that is rolled back.
Uploaded test files go to temporary folders, never to `STORAGE_DIR`. The exception is
`tests/test_audit_independence.py`, which checks real commits: its audit entries stay until
`dev_reset`. Speech and language-model tests use fake adapters.
