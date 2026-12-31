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

/// New passwords: 8 to 128 characters, no other rules (M1 decision 3).
String? validateNewPassword(AppLocalizations l10n, String? value) {
  final v = value ?? '';
  if (v.isEmpty) return l10n.validationRequired;
  if (v.length < 8 || v.length > 128) return l10n.validationPasswordLength;
  return null;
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
