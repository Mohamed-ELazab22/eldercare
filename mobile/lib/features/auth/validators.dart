import '../../l10n/app_localizations.dart';

// Form checks that mirror the backend rules, so most mistakes are caught before
// sending. The backend checks everything again.

final _email = RegExp(r'^[^@\s]+@[^@\s]+\.[^@\s]+$');

String? validateEmail(AppLocalizations l10n, String? value) {
  final v = value?.trim() ?? '';
  if (v.isEmpty) return l10n.validationRequired;
  if (v.length > 254 || !_email.hasMatch(v)) return l10n.validationEmail;
  return null;
}

/// New passwords: 8 to 128 characters (M1 decision 3), and not easy to
/// guess. No symbols or capitals are required.
String? validateNewPassword(AppLocalizations l10n, String? value) {
  final v = value ?? '';
  if (v.isEmpty) return l10n.validationRequired;
  if (v.length < 8 || v.length > 128) return l10n.validationPasswordLength;
  if (isEasyToGuess(v)) return l10n.validationPasswordEasy;
  return null;
}

/// The most common passwords of 8 characters or more. The same list as the
/// server's `backend/app/modules/auth/password_rules.py`: keep them in step.
const commonPasswords = {
  'password', 'password1', 'password12', 'password123', 'passw0rd', //
  'p@ssw0rd', 'p@ssword', 'iloveyou', 'princess', 'sunshine', 'football',
  'baseball', 'superman', 'starwars', 'whatever', 'trustno1', 'welcome1',
  'welcome123', 'letmein1', 'admin123', 'administrator', 'qwerty123',
  'qwerty12', '1q2w3e4r', '1q2w3e4r5t', 'q1w2e3r4', 'zaq12wsx', '1qaz2wsx',
  'qazwsxedc', 'asdf1234', 'abcd1234', 'abc12345', '12345qwert', 'aa123456',
  'a1234567', '1234qwer', 'computer', 'michelle', 'jennifer', 'internet',
  'changeme', 'eldercare', 'eldercare1', 'eldercare123', 'mohamed123',
  'ahmed123', 'egypt123',
};

/// Runs along these, read either way, count as sequences ("12345678",
/// "87654321", "abcdefgh", "qwertyui").
const _runs = [
  '01234567890',
  'abcdefghijklmnopqrstuvwxyz',
  'qwertyuiop',
  'asdfghjkl',
  'zxcvbnm',
];

/// True if [password] is a common password, one character or a group of up
/// to 4 repeated ("11111111", "abababab"), or a run along the digits, the
/// alphabet or a keyboard row. Only the whole password is compared:
/// "my-password-7" is fine.
bool isEasyToGuess(String password) {
  final v = password.trim().toLowerCase();
  if (commonPasswords.contains(v)) return true;
  for (var size = 1; size <= 4; size++) {
    if (v.length < 2 * size) break;
    final group = v.substring(0, size);
    if ((group * (v.length ~/ size + 1)).startsWith(v)) return true;
  }
  return _runs.any(
    (run) => run.contains(v) || run.split('').reversed.join().contains(v),
  );
}

String? validateRequired(AppLocalizations l10n, String? value) =>
    (value ?? '').isEmpty ? l10n.validationRequired : null;

/// Clinicians only (ADR-042): the syndicate registration number, 1 to 20
/// digits. Arabic-Indic digits count; the server stores them as 0-9.
final _syndicateNumber = RegExp(r'^[0-9٠-٩۰-۹]{1,20}$');

String? validateSyndicateNumber(AppLocalizations l10n, String? value) {
  final v = value?.trim() ?? '';
  if (v.isEmpty) return l10n.validationRequired;
  if (!_syndicateNumber.hasMatch(v)) return l10n.validationSyndicateNumber;
  return null;
}

String? validateFullName(AppLocalizations l10n, String? value) {
  final v = value?.trim() ?? '';
  if (v.isEmpty) return l10n.validationRequired;
  if (v.length < 2 || v.length > 120) return l10n.validationNameLength;
  return null;
}
