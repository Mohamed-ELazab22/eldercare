# Contributing to ElderCare

This is a graduation project. All changes reach `main` through a pull request with green CI.

## Ground rules

- Synthetic data only. Never commit `.env`, secrets, API keys, private keys, real recordings or real
  patient data. Downloaded datasets (DDInter, speech corpora) stay in folders outside the repository.
- Every sensitive endpoint goes through `backend/app/core/access.py`, and every new endpoint gets
  permission-matrix tests (allowed and denied callers, one audit row per 403). Hiding a button in
  the app is not access control.
- Tests and CI use fake speech and language-model adapters; CI never calls an external AI service.
- New user-facing text is added in both `mobile/lib/l10n/app_en.arb` and `app_ar.arb`, and screens
  have loading, empty, error and success states.

## Branches

Branch from an up-to-date `main`. One topic per branch:

| Prefix | For | Example |
|---|---|---|
| `feature/` | new functionality, usually split into backend and mobile | `feature/m6-backend`, `feature/m6-mobile` |
| `fix/` | a bug fix | `fix/remember-language` |
| `chore/` | tooling, CI, documentation, clean-up | `chore/explicit-gen-l10n` |

Never push directly to `main` and never force-push a shared branch.

## Commits

- Small commits that each pass the checks below.
- Subject line in the imperative or as `area: what changed`, lower case after the prefix, no full
  stop, about 72 characters at most. Areas used so far: `backend`, `mobile`, `ci`, `tests`.
  ```
  backend: safety check engine (same ingredient, DDInter pairs, coverage gaps)
  mobile: remember the chosen language on the phone and apply it at startup
  ```
- Add a body when the reason is not obvious from the diff.

## Pull requests and CI

1. Push the branch and open a pull request against `main`. Fill in the template
   (`.github/pull_request_template.md`): what changed, how to test, what you learned, screenshots for
   UI changes, and the checklist.
2. CI (`.github/workflows/ci.yml`) runs on every pull request and on pushes to `main`:
   - **Backend:** `ruff check`, `ruff format --check`, Alembic `upgrade head` → `downgrade base` →
     `upgrade head`, then `pytest` against a PostgreSQL 17 service container.
   - **Mobile:** `flutter pub get`, `flutter gen-l10n`, `flutter analyze`, `flutter test`.
3. A reviewer checks the change; it is merged only with green CI, as a **squash merge**, so `main`
   keeps one commit per pull request with the pull request title as its subject.
4. A milestone ends with an annotated tag on `main` (`m0-done` … `m9-done`).

## Running the checks locally

Run these before pushing, and check each command's own exit code (a pipe can hide a failure).

```powershell
# backend/ (virtual environment active; DATABASE_URL in ../.env)
ruff check .
ruff format --check .
alembic check          # models and migrations agree
pytest

# mobile/
flutter gen-l10n
flutter analyze
flutter test
```

Database migrations: one Alembic step at a time with an explicit target (`alembic upgrade head`,
`alembic downgrade 0009`), never chained with other commands. The local development database is
also the test database, so a mistaken downgrade drops real demo data. A migration must downgrade
cleanly; CI runs the full round trip.

Tests run each case in a transaction that is rolled back, so the local database is left as it was.
Use the synthetic fixtures in `backend/tests/fixtures/` and `backend/tests/data/`, never real data.
