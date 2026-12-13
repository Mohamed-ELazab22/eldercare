import '../../l10n/app_localizations.dart';
import 'api_error.dart';

/// The translated message for a failed call. The server's English message is
/// never shown: the app chooses its own text from the error code.
String errorMessage(AppLocalizations l10n, Object error) {
  final code = error is ApiError ? error.code : ApiError.unknown;
  return switch (code) {
    ApiError.network => l10n.errorNetwork,
    'invalid_credentials' => l10n.errorInvalidCredentials,
    'email_taken' => l10n.errorEmailTaken,
    'rate_limited' => l10n.errorRateLimited,
    'wrong_password' => l10n.errorWrongPassword,
    'validation_error' || 'invalid_specialty' => l10n.errorValidation,
    'forbidden' => l10n.errorForbidden,
    _ => l10n.errorUnknown,
  };
}
