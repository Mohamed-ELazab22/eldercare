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
- Flutter stable (3.50.x) with the Android SDK and an emulator or Android phone. The app compiles
  against Android API 37 (needed by the notifications package), so install SDK Platform 37 in the
  Android SDK Manager; the phone itself can run an older Android version.

## Setup (Windows PowerShell; macOS/Linux commands are similar)

### 1. Database (once)

Create a dedicated role and database as the `postgres` superuser (`psql -U postgres -h localhost`):

```sql
CREATE ROLE eldercare LOGIN PASSWORD '<choose-a-password>' NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE DATABASE eldercare OWNER eldercare ENCODING 'UTF8' TEMPLATE template0;
REVOKE ALL ON DATABASE eldercare FROM PUBLIC;
```

Copy `.env.example` to `.env` (repository root) and fill in:

- `DATABASE_URL`: the role password from above.
- `JWT_SECRET_KEY`: a random key of at least 32 characters
  (`python -c "import secrets; print(secrets.token_urlsafe(48))"`). The API does not start without it.
- `SEED_DEMO_PASSWORD`: the password for the demo users (8–128 characters).
- `STORAGE_DIR`: a private folder for uploaded documents, as an absolute path **outside** the
  repository, for example `D:\ElderCare-Data\files`. The API does not start without it, or when it is
  relative or inside the repository. The folder is created on the first upload.

`.env` is ignored by Git and must never be committed.

### 2. Backend

```powershell
cd backend
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
alembic upgrade head
python -m app.seed_demo      # demo users (safe to run again)
python -m app.seed_records   # optional: synthetic records for patient1 (M3)
python -m app.import_ddinter --dir D:\ElderCare-Data\ddinter --retrieved 2026-12-18  # M5, see below
python -m app.import_catalog   # M5: the 45-product brand list (after import_ddinter)
python -m app.seed_medications  # optional: medications, reminders, answers (M4/M5; needs the imports)
python -m app.seed_rehab   # optional: doctor2 -> physio1 referral of patient1, plan, a week of answers (M6)
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Check: <http://127.0.0.1:8000/api/v1/health> returns `{"status":"ok","database":"ok",...}`; API docs at <http://127.0.0.1:8000/docs>.

Demo users (synthetic data; password = `SEED_DEMO_PASSWORD`): `patient1`–`patient3`, `doctor1`–`doctor2`,
`physio1`–`physio2`, each `@eldercare.example`. Professional accounts are demonstration accounts.

Try the API in `/docs`: call `POST /api/v1/auth/login`, copy `access_token` from the response, click
**Authorize**, paste it, then call protected endpoints such as `GET /api/v1/profiles/me`.
Access tokens expire after 15 minutes; get a new pair with `POST /api/v1/auth/refresh`.
Login is limited to 5 attempts and registration to 3 per minute per IP address.

Care relationships (M2): a patient or doctor creates a code with `POST /api/v1/invitations`; the other
side checks it with `POST /api/v1/invitations/preview` and answers with `/accept` or `/reject`
(entering codes is limited to 10 per minute per user). The patient manages scopes with
`PUT /api/v1/relationships/{id}/consents`; either side ends a relationship with
`POST /api/v1/relationships/{id}/terminate`. A related doctor can read
`GET /api/v1/patients/{patient_id}/profile`; anyone else gets 403, recorded in the audit log.

Medical records (M3), all under `/api/v1/patients/{patient_id}/`: `history`, `diagnoses`, `allergies`
and `vitals` (list, add, edit; vitals also delete), and `documents` (list, upload). A document is
downloaded with `GET /api/v1/documents/{id}/download` and deleted with `DELETE /api/v1/documents/{id}`.

- Doctors need the `medical_records` scope for the first four and `documents` for documents.
  Only doctors add diagnoses and allergies.
- Only the person who recorded an entry edits it. History, diagnoses and allergies are never deleted.
  A patient deletes the vital signs and documents they added themselves; a doctor deletes only their
  own uploads, and only while they still have `documents`. Deleting is permanent (row and file).
- Vital signs are checked against data-entry limits (SRS 6.7), which catch typing mistakes and are
  **not** clinical limits. The measurement time may be at most 5 minutes in the future.
- Documents: PDF, JPEG or PNG, at most 10 MB and 50 per patient. The type is decided from the file's
  content, not its name. This is not a virus scan.
- The audit log records every create, edit, delete and download, and each section a doctor reads,
  without any medical content.

Medications and reminders (M4):

- `GET/POST /api/v1/patients/{patient_id}/medications`, `PATCH .../medications/{id}` and
  `POST .../medications/{id}/stop`: doctor-managed medications. Only doctors with the `medications`
  scope add them; only the prescribing doctor edits or stops one; other linked doctors with the
  scope read it; the patient never changes it. From M5 a new medication needs a safety check
  (below) and is linked to a catalog product, or saved as free text (`unmapped`).
- `GET/POST /api/v1/personal-reminders`, `PATCH/DELETE /api/v1/personal-reminders/{id}`: the
  patient's own reminders, never prescriptions. Deleting hides a reminder but keeps its answers.
  `GET /api/v1/patients/{patient_id}/personal-reminders` shows doctors the shared ones, labelled
  "patient-reported, unverified".
- A schedule (SRS 6.5) has 1–6 local times, weekdays, and start and optional end dates, in the
  patient's profile time zone. Each change starts a new **schedule version** from that moment, so
  past doses never change. Changing the profile time zone does the same for running schedules.
- `GET /api/v1/me/occurrences?from=...&to=...` (at most 31 days): the patient's doses with their
  status: `taken`, `skipped`, `due` (no answer yet, up to 24 hours after), or `not_recorded`
  (no answer after 24 hours; this never means "missed").
- `POST /api/v1/adherence/medications`: Taken or Skipped, from 1 hour before until 24 hours after
  the dose. The app sends a `client_operation_id`; the same request again returns the saved answer
  (200). A second, different answer for the same dose gets 409 with the saved one: answers are final.
- `GET /api/v1/patients/{patient_id}/adherence?days=7|30`: Taken, Skipped and Not Recorded counted
  separately. Doctors see shared reminders only.
- The audit log records every add, edit, stop, delete, share and unshare, and each time a doctor
  reads medications, shared reminders or adherence; single answers are not logged.

Medication Safety Check (M5):

- The medicine catalog comes from two imports, run once (and again after a new download):
  1. `python -m app.import_ddinter --dir <folder> --retrieved <date>` reads the eight DDInter
     download files from a local folder outside the repository: download
     `ddinter_downloads_code_A.csv` and the files for B, D, H, L, P, R and V from
     <https://ddinter.scbdd.com/download/>, keep their names, and give the download date.
     It stores the interaction pairs and one generic catalog entry per DDInter drug (~18 s).
  2. `python -m app.import_catalog` reads the 45-product demonstration brand list,
     `backend/data/egypt_brands.csv` (team-verified; ingredient names must be DDInter names).
  The DDInter files are never committed (licence below); CI uses the invented fixture in
  `backend/tests/fixtures/ddinter_synthetic/`.
- `GET /api/v1/catalog/search?q=` (doctors and patients): up to 10 brand or generic products,
  English or Arabic names; only the first can be `confident`, and the doctor still confirms.
- `POST /api/v1/patients/{patient_id}/safety-checks` (doctors with `medications`) compares a
  catalog product, or a typed name, with the patient's active medications from every doctor and
  the reminders the patient shares. Findings come only from DDInter and the catalog (same
  ingredient). Pairs the data does not cover are listed as gaps ("review manually"); the result
  is never called safe. `POST .../safety-checks/{id}/decision` records proceed, modify or cancel;
  proceeding with a Major finding needs a reason.
- `POST .../medications` then needs the proceeded check (`safety_check_id`): same doctor, same
  product or name, unused, at most 30 minutes old, and nothing compared has changed since;
  otherwise 409 `safety_check_stale`. A finding never blocks the save.
  `POST .../medications/{id}/link-product` lets the prescriber link a free-text medication to a
  product once, with its own check. Reminders take an optional `catalog_product_id`.
- AI steps are off unless `LLM_PROVIDER` is set (`none` by default; `fake` only for tests;
  `gemini` for the real provider, which needs `GEMINI_API_KEY` in `.env` and uses
  `GEMINI_MODEL`, default `gemini-3.5-flash-lite`):
  `POST /api/v1/catalog/suggest` (doctors, 20 per minute) and the "AI warning, unverified" for
  uncovered pairs, which also needs `AI_WARNING_ENABLED=true`. Only medicine names are sent.
- Voice instructions (M7) need `ASR_PROVIDER=whisper` (a Whisper model run on the backend's
  CPU; install the optional packages with `pip install -e ".[voice]"`) and a real
  `LLM_PROVIDER`; otherwise the upload answers 503 `voice_not_configured` and the doctor writes
  plain text. `POST /api/v1/patients/{id}/instructions/voice` takes an M4A file (at most
  5 minutes and 25 MB) and returns at once; the draft is made in the background (poll
  `GET /api/v1/instructions/{id}/voice`). The LLM gets the transcript with the patient's name
  replaced by `[PATIENT]` and catalog medicine names as spelling hints. Drafts stay visible to
  the author only until `POST .../approve`; `.../reject`, `.../voice/retry`,
  `.../voice/restructure` and `PUT .../draft` complete the flow. Audio is deleted 30 days after
  approval or rejection (at each upload, or `python -m app.purge_voice_audio`).
- `python -m app.eval_voice --out <folder>` (needs a real `LLM_PROVIDER` and the imported catalog)
  runs the synthetic transcripts in `backend/tests/data/voice_faithfulness_cases.csv` through the
  drafting steps and checks each draft for omitted doses or precautions, wrong fields, wrong or
  added medicines and the patient's name; it writes `voice_report.md` and `voice_drafts.json`.
- `python -m app.eval_safety --data <folder>` measures name matching (on
  `backend/tests/data/name_matching_testset.csv`), a local pair set and, with a provider, the
  AI-warning sample; it writes `eval_report.md` to that folder.

Data source: interactions come from the DDInter downloadable dataset (8 ATC-group files;
Xiong et al., *Nucleic Acids Research*, 2024; <https://ddinter2.scbdd.com>), licensed
CC BY-NC-SA 4.0, used here for non-commercial education and demonstration. DDInter's terms say
that the absence of an interaction does not necessarily mean no interactions exist.

`seed_medications` adds, for `patient1`, Glucophage (08:00 and 20:00) and Marevan (14:00) from
doctor1, a shared reminder linked to the generic "Vitamin D" (21:00) and a private one (13:00);
for `patient2`, Concor (08:00) from doctor1; and 10 days of answers with some doses left
unanswered. The M5 demo then adds Cordarone for patient1 (Major with Marevan) and Norvasc for
patient2 (not covered). Doctors see the data only after linking and getting `medications`. It adds
nothing if either patient already has a medication or reminder, and stops if the imports have not
run.

`seed_records` adds 90 days of vital signs, some history, a diagnosis, an allergy and one generated
PDF for `patient1` (all synthetic). doctor1 sees them only after linking with patient1 and getting the
scopes. It adds nothing if patient1 already has records.

`seed_rehab` adds the M6 story: a care relationship doctor2 – patient1 with only the
`rehabilitation` scope (the one seed that creates a link; M6 decision 7), doctor2's referral of
patient1 to physio1, consented and accepted, a plan with 3 exercises, and a week of answers with
two painful ones (pain 7 and 8) and some left unanswered. If doctor2 and patient1 are already
linked, the existing link is used; the command stops if it lacks the rehabilitation scope. It adds
nothing if patient1 already has a referral.

`seed_story` prepares the whole demo story (M9) in one command, after `seed_demo` and the two
imports: it runs `seed_medications`, `seed_records` and `seed_rehab`, then adds one approved
instruction from doctor2 to patient1 with its notification. Each step adds nothing that is
already there, so it is safe to run again. It refuses when `ENVIRONMENT=production`.

```powershell
python -m app.seed_story
```

Backup and restore (M9). `pg_dump` and `pg_restore` come with PostgreSQL; give their folder with
`--pg-bin` when they are not on PATH.

```powershell
python -m app.backup_db backup --out D:\ElderCare-Backups --pg-bin "C:\Program Files\PostgreSQL\17\bin"
python -m app.backup_db restore --from D:\ElderCare-Backups\eldercare-<date>-<time> --database eldercare_restore --files-to D:\ElderCare-Restore\storage --pg-bin "..." --confirm-restore
```

A backup is a folder with `database.dump` (the whole database), `files.zip` (everything under
`STORAGE_DIR`) and `manifest.json` (row count of each table). `restore` loads the dump into an
existing, empty database (created first by the PostgreSQL administrator, owned by `eldercare`),
then checks every table against the manifest. It refuses the database in `DATABASE_URL` and any
database that already has tables, and it unpacks files only into a folder that does not exist yet.
After a real loss, restore into a new database, check it, then point `DATABASE_URL` and
`STORAGE_DIR` at the restored copies. The database password is passed to the tools in
`PGPASSWORD`, never on the command line, and is never printed. Backups hold synthetic patient data
in this project; keep them out of the repository.

Developer commands (from `backend/`, local development only):

```powershell
python -m app.audit_tail          # latest 20 audit entries (-n 50 for more); read-only
python -m app.dev_reset --confirm-delete-demo-activity
python -m app.demo_denied_access   # with the server running: doctor2 asks for patient1's profile
```

`dev_reset` deletes all invitations, relationships, consents, medical records, documents,
medications, reminders, adherence answers, safety checks, referrals, rehabilitation plans,
exercise answers, progress reports, instructions, notifications and audit entries (users and the
imported medicine catalog stay), so a demo can start again. Stored files are deleted one by one, only those the
database lists; the storage folder itself is never removed. It refuses when `ENVIRONMENT=production`, when the database host is not
`localhost` or `127.0.0.1`, or without the confirmation flag. The audit log is otherwise
append-only: the database rejects any UPDATE or DELETE on it.

`demo_denied_access` shows the M2 access check from outside the app: it logs in as `patient1`
and `doctor2` against the running server (`--base-url`, default `http://127.0.0.1:8000/api/v1`),
requests the patient's profile as the doctor, prints the status and error code (403 `forbidden`
when they are not linked), then the latest audit entries with the `access.denied` row. The password
comes from `SEED_DEMO_PASSWORD` in `.env` and is never printed. `--doctor` and `--patient` pick other
demo users. It refuses when `ENVIRONMENT=production` or the server is not on this computer.

Tests and lint (from `backend/`). Tests use the database from `DATABASE_URL` but run each test
inside a transaction that is rolled back, so they leave no data behind. Uploaded test files go to
temporary folders, never to `STORAGE_DIR`. The exception is `tests/test_audit_independence.py`, which
checks real commits: it deletes the users and documents it creates, but its audit entries stay
(append-only) until `dev_reset`.

```powershell
ruff check .
ruff format --check .
pytest
```

### 3. Mobile app

```powershell
cd mobile
flutter pub get
flutter gen-l10n       # generates lib/l10n/app_localizations*.dart from lib/l10n/*.arb
flutter analyze
flutter test
flutter run            # with the emulator running and the backend started
```

The generated `app_localizations*.dart` files are not in Git. `flutter analyze` and `flutter test` do
not create them, so if you see many errors about `AppLocalizations` or `app_localizations.dart`, run
`flutter gen-l10n` again.

The app calls `http://10.0.2.2:8000/api/v1` by default (the emulator's address for the host computer).
For a physical phone on the same Wi-Fi, pass the computer's address:
`flutter run --dart-define=API_BASE_URL=http://<computer-ip>:8000/api/v1`,
and start the backend with `--host 0.0.0.0` so the phone can reach it.

Trying the app (backend running, demo users seeded):

1. Log in as `patient1@eldercare.example` with the `SEED_DEMO_PASSWORD` from `.env`.
   The patient home opens in the language saved in the profile. The phone also remembers
   the last chosen language, so the app keeps it when the server cannot be reached.
2. **Profile** (top bar): edit the details, change the password, log out, or deactivate the account.
3. Log in as `doctor1@eldercare.example`: the home shows the "Demo account" badge and
   **Find a physiotherapist** (search by name, filter by specialty).
4. Register a new doctor or physiotherapist: the home asks to complete the profile
   (specialty and institution) until it is filled in.
5. **Server status** on the login screen checks the backend and database.
6. Care relationships (M2): as `patient1`, open **My care team** → **Invite a doctor**, switch on the
   information to share, and create a code. As `doctor1`, open **My patients** → **Enter a code**,
   check the preview (patient name and requested sharing only), and accept. The patient can then
   change what is shared or end the relationship from **My care team**; each change appears in
   `python -m app.audit_tail`. The app shows a doctor only their own patients, so an unrelated
   doctor's denied request (403) is shown with `python -m app.demo_denied_access` (see Backend).
7. Medical records (M3; run `python -m app.seed_records` first for synthetic data): as `patient1`,
   open **My records**. History, diagnoses, allergies and vital signs are listed with who
   added each entry; the patient adds history and vital readings, and only the doctor adds
   diagnoses and allergies. **Vital signs** shows a chart for 7, 30 or 90 days (blood pressure has
   two lines: upper and lower number) and the readings; a reading outside the allowed range is
   refused before it is sent. **Documents** uploads a PDF, JPEG or PNG (the phone refuses a file
   over 10 MB before sending) and opens it in the phone's viewer.
8. As `doctor1` with an active relationship: **My patients** → **Open medical records**. Only the
   sections the patient shares can be opened; the others show "Not shared by the patient".
9. Medications (M4; run `python -m app.seed_medications` first for synthetic data): as `patient1`,
   the home lists **Today's medications** in three groups: **Now** (can be answered now, with a
   green border), **Upcoming** and **Done**. **Taken** or **Skipped** is sent after a 5-second
   **Undo** period (at once if the app goes to the background); a saved answer cannot be changed.
   **Remind me later** sets one more reminder in 15 minutes. **My medications** shows the
   doctor's medications and the patient's own reminders in separate sections; a reminder is
   never presented as a prescription. **Adherence history** counts Taken, Skipped and
   Not recorded (no answer was saved, which does not mean the dose was missed).
10. As `doctor1` with the `medications` scope shared: **Open medical records** → **Medications**.
    The doctor adds medications and can change or stop only their own; reminders the patient
    chose to share are labelled "Patient-reported, unverified". The adherence summary is below.

11. Medication Safety Check (M5; run the two imports and `python -m app.seed_medications` first): as
    a linked doctor with `medications`, **Add medication** → **Choose the medicine** (English or
    Arabic brand name, or an English ingredient name) → **Confirm this medicine** → fill in the form
    → **Run the safety check**. The panel shows the findings with their source, the pairs to review
    manually, and what was compared. **Proceed and save** saves the medication (a Major finding needs
    a reason); **Modify** returns to the form; **Cancel** saves nothing. If the check expired or
    the patient's medicines changed, it is run again. For `patient1`, Cordarone gives a Major
    finding with Marevan; for `patient2`, Norvasc gives an incomplete check with Concor.
    - A medicine that is not in the list can be saved as free text after a warning. Its prescriber can
      link it later, once, with **Link to a medicine**.
    - The patient's reminder form has an optional link to a medicine from the list. A linked reminder
      that is also shared is included in doctors' checks.
    - "AI suggestion" results and "AI warning, unverified" cards appear only when the server has an AI
      provider; it has none by default.
    - **Profile** → **About ElderCare** lists the data sources and licences.

Medication reminders on the phone (M4):

- Reminders are local notifications for the next 72 hours (at most 50), refreshed when the app
  opens, comes back to the foreground, or a medication or reminder changes. Open the app at least
  once every three days to keep them coming. Logging out cancels them all.
- The notification text is always generic ("Time for your medication"); it never shows a
  medication name. Tapping it opens Home with a **Medication due now** card at the top for that
  dose (and any other open dose at exactly the same time); if it was already answered, Home opens
  as usual. Home also reloads the doses whenever the app comes back to the front. Times follow the time zone in the patient's profile; the home warns when the
  phone's time zone gives different clock times.
- Android 13+ asks for permission to show notifications. Without "Alarms & reminders" access a
  reminder may arrive a few minutes late; the home explains how to allow it.

Downloaded documents are kept in the app's private cache only while they are being viewed; the
cache is cleared on logout, on deactivation, when the session ends and when the app starts. A
viewer app that saves its own copy is outside the app's control.

How the app keeps you signed in:

- Tokens are stored with `flutter_secure_storage` (Android Keystore encryption), never in plain files.
- The access token lasts 15 minutes. When a request gets 401, the app refreshes the token once
  and repeats the request; requests failing at the same time share one refresh, because the
  server treats a reused refresh token as theft and signs out every device.
- If the refresh is refused (expired, revoked, deactivated, or password changed elsewhere),
  the app returns to the login screen.

The Cairo font is bundled in `mobile/assets/fonts/cairo/` under the SIL Open Font License
(`OFL.txt`); the app's licences page lists it.

## Demo deployment on the local network (M9)

The demo server is a laptop; the phone reaches it over Wi-Fi with HTTPS (ADR-032). A public
certificate authority cannot certify a private IP address, so the project makes its own small
one, and the release app trusts only that authority. Keep the certificate folder outside the
repository; `ca.key` and `server.key` are private keys and are never shared or committed.

1. Use a stable address. The simplest is the laptop's own Windows Mobile Hotspot (the laptop is
   always `192.168.137.1` there) with the phone connected to it.
2. Certificates (from `backend/`, virtual environment active; `openssl` comes with Git for Windows):
   ```powershell
   python -m app.lan_cert ca --dir D:\ElderCare-Data\tls       # once
   python -m app.lan_cert server --dir D:\ElderCare-Data\tls   # again whenever the address changes
   ```
   `server` names the laptop's current addresses, `127.0.0.1` and `10.0.2.2` (the emulator);
   add others with `--ip`.
3. Server (from `backend/`):
   ```powershell
   uvicorn app.main:app --host 0.0.0.0 --port 8443 --ssl-keyfile D:\ElderCare-Data\tls\server.key --ssl-certfile D:\ElderCare-Data\tls\server.crt
   ```
   Windows asks once whether to allow Python on networks: allow private networks only.
4. App (from `mobile/`):
   ```powershell
   .\tool\build_lan_apk.ps1 -ServerIp 192.168.137.1 -TlsDir D:\ElderCare-Data\tls
   adb install -r build\app\outputs\flutter-apk\app-release.apk
   ```
   The script builds a release APK that calls `https://<ServerIp>:8443/api/v1` and trusts only
   `ca.crt` (passed as `API_CA_CERT`), not even the public authorities. A server with any other
   certificate is refused. The APK is signed with the development key: fine for the demo, not
   for a store. A new address needs a new server certificate and a new APK; the CA stays.
5. Check: the phone's browser shows a certificate warning for
   `https://<ServerIp>:8443/api/v1/health` (the browser does not trust the project's authority;
   the app does), and the app logs in.

Development builds keep using `http://10.0.2.2:8000` with no `API_CA_CERT`.

## CI

GitHub Actions (`.github/workflows/ci.yml`) runs on every pull request: backend `ruff check`, `ruff format --check`, Alembic migrations, and `pytest` against a PostgreSQL 17 service container; mobile `flutter analyze` and `flutter test`. External AI services are never called in CI.

## Rules

- Never commit secrets, `.env` files, API keys, real recordings, or real patient data.
- All changes reach `main` through pull requests with green CI.
