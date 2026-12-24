# ElderCare

[![CI](https://github.com/Mohamed-ELazab22/eldercare/actions/workflows/ci.yml/badge.svg)](https://github.com/Mohamed-ELazab22/eldercare/actions/workflows/ci.yml)

Elderly patients often take many medicines prescribed by several doctors, and many also follow a
rehabilitation programme. That information is scattered: one doctor does not see what another
prescribed, reminders and adherence live on paper or in memory, and the physiotherapist cannot tell
whether exercises are being done. **ElderCare** is a mobile app (Arabic and English) with a backend
that brings the patient, their doctors and their physiotherapist together. The patient decides who
sees what, every prescription is checked against documented interactions before it is saved, and
reminders run on the phone itself.

> **Academic prototype.** Graduation project; demo accounts and synthetic data only. Professional
> accounts are demonstration accounts. Not approved for real clinical use.

## Contents

- [Features by role](#features-by-role)
- [Architecture](#architecture)
- [Tech stack](#tech-stack)
- [Repository structure](#repository-structure)
- [Quick start](#quick-start)
- [Running the tests](#running-the-tests)
- [Demo deployment on the local network (M9)](#demo-deployment-on-the-local-network-m9)
- [Data sources and licences](#data-sources-and-licences)
- [Known limitations](#known-limitations)
- [Team](#team)

## Features by role

**Patient**
- Uses the app alone, with no doctor needed: personal medication reminders (never shown as
  prescriptions), vital signs with 7/30/90-day charts, medical history, documents.
- Links a doctor with a one-time invitation code and controls four sharing scopes per doctor:
  medical records, medications, documents, rehabilitation. Changes take effect on the next request.
- On-device reminders for the next 72 hours; Taken / Skipped / Remind me later with a short Undo.
  A dose with no answer is shown as *Not recorded*, never as missed.
- Consents to referrals, answers exercises (done / not done, pain 0–10, difficulty), reads
  approved instructions, and sees in-app notifications.

**Doctor**
- Sees only linked patients, and only the sections each patient shares (unshared sections show
  "Not shared by the patient").
- Prescribes from a catalog of 45 Egyptian brands and the DDInter generic names. Before saving, a
  **Medication Safety Check** lists same-ingredient and documented interaction findings with their
  source, and marks pairs the data does not cover as "Not adequately covered — review manually".
  The app never says "safe".
- Refers a patient to a physiotherapist, reads progress reports and comments on them.
- Writes instructions, or records them by voice: speech-to-text and a language model produce a
  draft that stays a draft until the doctor edits and approves it.
- Home dashboard: patients with low adherence, doses not answered today. Patient progress screen
  with adherence and pain charts and a timeline.

**Physiotherapist**
- Sees a limited preview of a referral (reason, goals, precautions, without the patient's identity)
  until accepting it.
- Builds a versioned plan of scheduled exercises, follows the answers, writes append-only progress
  reports.
- Home dashboard: high pain answers (7 or above), plans with no answers for 3 days.

**Across the system**
- Every sensitive request is checked by one backend access policy (`backend/app/core/access.py`);
  every denial is written to an append-only audit log.
- Argon2id passwords, 15-minute access tokens, rotating refresh tokens with reuse detection, rate
  limits, file-type validation by content, HTTPS on the demo network.
- Arabic (right to left) and English, text scaling up to 1.5×, 48 dp touch targets.

## Architecture

One FastAPI backend split into domain modules (router → service → models), one PostgreSQL database,
and a Flutter app. Uploaded files sit in a private folder on the server. Voice is processed in a
background task with a local Whisper model; only medicine names, or a transcript with the patient's
name replaced by `[PATIENT]`, are sent to the language model.

```mermaid
flowchart LR
    subgraph Phone["Android phone - Flutter app"]
        UI["Screens (ar/en, RTL)"]
        SS["Secure token storage"]
        LN["Local reminders (72 h window)"]
    end

    subgraph Server["Backend computer"]
        API["FastAPI /api/v1<br/>router -> service -> models"]
        ACC["core/access.py<br/>single access policy"]
        AUD["Append-only audit log"]
        BG["Background tasks<br/>(voice pipeline)"]
        WH["Whisper small on CPU"]
        DB[("PostgreSQL 17<br/>Alembic migrations")]
        FS[("STORAGE_DIR<br/>private files")]
    end

    LLM["Google Gemini API<br/>(medicine names, redacted text)"]
    DATA["DDInter files + 45-brand list<br/>(imported locally)"]

    UI -- "HTTPS + JWT" --> API
    API --> ACC --> AUD
    API --> DB
    API --> FS
    API --> BG --> WH
    BG --> LLM
    API -- "name suggestions,<br/>AI warning" --> LLM
    DATA -- "import commands" --> DB
    UI --> LN
    UI --> SS
```

- The app polls for notifications (every 60 s and on resume); there are no push notifications.
- Medication reminders are scheduled on the phone, so they work without a network connection.
- The language model is optional: with `LLM_PROVIDER=none` (the default) every AI step is hidden
  and the rest of the app works.

## Tech stack

| Area | Technology |
|---|---|
| Mobile | Flutter 3.50 (Dart 3.14), Riverpod, go_router, Dio, `flutter_local_notifications`, `flutter_secure_storage`, `fl_chart`, `record` |
| Backend | Python 3.12, FastAPI, Pydantic, SQLAlchemy 2, Alembic, pwdlib (Argon2id), PyJWT, slowapi, rapidfuzz, httpx2 |
| Database | PostgreSQL 17 |
| Speech | Whisper small (`IbrahimAmin/code-switched-egyptian-arabic-whisper-small`) with PyTorch and Transformers on the CPU (optional `voice` extra) |
| Language model | Google Gemini (`gemini-3.5-flash-lite` by default), optional |
| CI | GitHub Actions: ruff, Alembic up/down/up, pytest on PostgreSQL 17; flutter analyze and flutter test |

## Repository structure

```
.github/    CI workflow and pull request template
backend/    FastAPI app, Alembic migrations, tests, brand list, command-line tools
mobile/     Flutter app (Android first), tests, release build script
ml/         speech model evaluation and the (not yet run) LoRA fine-tuning script
```

Each folder has its own README with details.

## Quick start

You need Python 3.12+, PostgreSQL 17, and Flutter 3.50 with the Android SDK (SDK Platform 37) and
an emulator or Android phone. Commands are for Windows PowerShell; macOS and Linux are similar.

**1. Database (once).** As the `postgres` superuser (`psql -U postgres -h localhost`):

```sql
CREATE ROLE eldercare LOGIN PASSWORD '<choose-a-password>' NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE DATABASE eldercare OWNER eldercare ENCODING 'UTF8' TEMPLATE template0;
REVOKE ALL ON DATABASE eldercare FROM PUBLIC;
```

**2. Configuration.** Copy `.env.example` to `.env` in the repository root and fill in at least
`DATABASE_URL`, `JWT_SECRET_KEY`, `STORAGE_DIR` (an absolute path outside the repository) and
`SEED_DEMO_PASSWORD`. Every variable is explained in `.env.example`. `.env` is never committed.

**3. Backend.**

```powershell
cd backend
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
alembic upgrade head
python -m app.seed_demo            # demo users
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Check <http://127.0.0.1:8000/api/v1/health> (`"status":"ok"`) and the API docs at
<http://127.0.0.1:8000/docs>. For the medication catalog (DDInter download and import), the full
demo story and the developer commands, see [backend/README.md](backend/README.md).

Demo users (password = `SEED_DEMO_PASSWORD`): `patient1`–`patient3`, `doctor1`–`doctor2`,
`physio1`–`physio2`, each `@eldercare.example`.

**4. Mobile app.**

```powershell
cd mobile
flutter pub get
flutter gen-l10n
flutter run          # emulator running, backend started
```

The app calls `http://10.0.2.2:8000/api/v1` by default (the emulator's address for the host
computer). For a phone, see [mobile/README.md](mobile/README.md).

## Running the tests

```powershell
# backend/ (uses DATABASE_URL; each test runs in a transaction that is rolled back)
ruff check .
ruff format --check .
pytest

# mobile/
flutter gen-l10n
flutter analyze
flutter test
```

CI (`.github/workflows/ci.yml`) runs the same checks on every pull request, plus Alembic
`upgrade head`, `downgrade base` and `upgrade head` against a PostgreSQL 17 service container.
Tests use fake speech and language-model adapters; CI never calls an external AI service. See
[CONTRIBUTING.md](CONTRIBUTING.md) for the workflow.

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

## Data sources and licences

| Source | Used for | Licence |
|---|---|---|
| DDInter downloadable dataset (8 ATC-group files A, B, D, H, L, P, R, V) | Drug–drug interaction findings | CC BY-NC-SA 4.0; downloaded by each developer, **never committed** |
| ElderCare brand list, `backend/data/egypt_brands.csv` (45 products) | Egyptian brand names mapped to DDInter ingredients | Compiled and verified by the project team |
| `IbrahimAmin/code-switched-egyptian-arabic-whisper-small` | Speech-to-text for voice instructions | Apache-2.0; downloaded on first use, not committed |
| Casablanca (Egyptian subset), MGB-3 Egyptian | Evaluation of speech models only | CC BY-NC-ND 4.0; academic research use. Not committed |
| Cairo font | App typeface | SIL Open Font License 1.1 (bundled with `OFL.txt`) |

Full attributions and conditions are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). DDInter's
terms note that the absence of an interaction does not mean no interaction exists, which is why the
app never reports a combination as safe.

## Known limitations

- **Interaction coverage.** The DDInter downloads have no cardiovascular (C) or nervous-system (N)
  file, so most combinations of those drugs, the most common in elderly patients, are shown as
  "not adequately covered — review manually". This is a demonstration source, not a clinical
  knowledge base. There is no same-class, drug–allergy, drug–food or drug–disease check.
- **AI warning.** The optional "AI warning, unverified" for uncovered pairs was evaluated on a small
  sample made of the catalog's own drugs; it was weak on specialist drugs in a random sample.
- **Voice.** The speech model was evaluated on public test sets, not on real doctor dictation.
  Dictation entirely in English comes out in Arabic script. Name redaction catches only the
  spelling in the patient's profile. Medicine names in drafts can be misspelled, so the doctor
  reviews every draft. The speech model is ready-made; our own fine-tuning has not been run.
- **Reminders.** They cover the next 72 hours and refresh when the app opens; a doctor's change
  reaches the phone only then. Aggressive battery savers can delay them.
- **Offline.** Answers need a connection (no offline queue). An answer is final after the Undo period.
- **Files.** Type is checked by content; this is not a virus scan. A phone viewer app may keep its
  own copy of an opened document.
- **Deployment.** One laptop on a local network, Android only, release APK signed with the
  development key. Rate limits are kept in memory (one server process).
- **Not built:** messaging, push notifications, email verification and password reset, offline
  answers, iOS validation, cloud hosting.

## Team

Graduation project, Artificial Intelligence program, Faculty of Computers and Artificial
Intelligence, Beni Suef National University (BNSU), academic year 2026/2027.

**Team members**

- Mohamed Ahmed El-Azab
- Shahd El-Sayed Hosny
- Youssef Hussein Mohamed
- Mohamed Gomaa Abu Bakr
- Gehad Mahmoud Kamel
- Rama Ali Taha

**Supervision**

| Role | Name |
|---|---|
| Supervisor | Dr. Farid Ali |
| Co-supervisor | Dr. Abdelrahman Hashem |
| Program director | Dr. Sherif Mostafa |
