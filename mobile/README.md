# ElderCare mobile app

Flutter app, Android first, Arabic (right to left) and English. Flutter 3.50 stable; the app
compiles against Android API 37 (install SDK Platform 37), and the phone can run an older Android.

## Layout

```
lib/core/        API client, session and token refresh, routing, theme, text direction helpers, clock
lib/features/    one folder per feature: auth, profile, home, care, records, medications, safety,
                 rehab, instructions, notifications, dashboard, progress, directory, about, health
lib/l10n/        translations (app_en.arb, app_ar.arb); Dart code is generated from them
assets/fonts/    Cairo font with its licence (OFL.txt)
test/            widget and unit tests
tool/            build_lan_apk.ps1: release APK for the demo network
android/, ios/   platform projects (Android is the validated platform)
```

## Run

```powershell
flutter pub get
flutter gen-l10n       # generates lib/l10n/app_localizations*.dart (not in Git)
flutter run            # emulator running, backend started
```

If you see many errors about `AppLocalizations`, run `flutter gen-l10n` again: `flutter analyze`
and `flutter test` do not create the generated files.

- **Emulator:** the app calls `http://10.0.2.2:8000/api/v1` by default.
- **Phone over USB:** `adb reverse tcp:8000 tcp:8000`, then
  `flutter run --dart-define=API_BASE_URL=http://127.0.0.1:8000/api/v1`.
- **Phone on the same Wi-Fi:** `flutter run --dart-define=API_BASE_URL=http://<computer-ip>:8000/api/v1`
  with the backend started on `--host 0.0.0.0`. Plain HTTP is allowed in debug builds only.
- **Demo release build over HTTPS:** `tool/build_lan_apk.ps1` (see the root README).

Build-time settings (`--dart-define`): `API_BASE_URL` (server address) and `API_CA_CERT` (the
demo certificate authority, set by the build script; the release app then trusts only it).

## Tests

```powershell
flutter analyze
flutter test
```

## Trying the app

Log in with a demo user (`patient1@eldercare.example`, `doctor1@…`, `physio1@…`; password
`SEED_DEMO_PASSWORD` from `.env`). Seed data first (see `backend/README.md`).

- **Patient:** Home lists today's doses as Now / Upcoming / Done; Taken or Skipped is sent after a
  5-second Undo. **My medications** keeps doctor medications and personal reminders apart.
  **My care team** creates invitation codes and switches sharing per doctor. **My records**,
  **My rehabilitation** and **My instructions** are on Home.
- **Doctor:** **My patients** → enter a code, then open a patient: only shared sections open.
  **Add medication** runs the safety check before saving. **Patient progress** shows the charts.
- **Physiotherapist:** **My referrals** shows the preview, accept or reject, then the plan editor,
  answers and reports.

## How the app handles sessions, reminders and files

- Tokens are kept with `flutter_secure_storage`. On a 401 the app refreshes once and repeats the
  request; simultaneous failures share one refresh, because the server treats a reused refresh
  token as theft. App backup and device transfer are turned off.
- Reminders are local notifications for the next 72 hours (at most 50), refreshed when the app opens
  or resumes and after any schedule change; logout cancels them. The text is always generic ("Time
  for your medication") and never shows a medicine name. Without exact-alarm permission a reminder
  may be a few minutes late.
- Downloaded documents stay in the app's private cache while viewed and are cleared on logout,
  deactivation, session end and app start.
