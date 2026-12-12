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

Setup and run instructions are added with the M0 foundation.

## Rules

- Never commit secrets, `.env` files, API keys, real recordings, or real patient data.
- All changes reach `main` through pull requests with green CI.
