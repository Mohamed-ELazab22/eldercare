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
    'profile_incomplete' => l10n.errorProfileIncomplete,
    'invitation_not_found' => l10n.errorInvitationNotFound,
    'invitation_expired' => l10n.errorInvitationExpired,
    'invitation_not_pending' => l10n.errorInvitationNotOpen,
    'already_linked' => l10n.errorAlreadyLinked,
    'too_many_invitations' => l10n.errorTooManyInvitations,
    'relationship_ended' => l10n.errorRelationshipEnded,
    _ => l10n.errorUnknown,
  };
}
