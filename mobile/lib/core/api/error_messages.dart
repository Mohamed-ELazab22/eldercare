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
    'weak_password' => l10n.errorWeakPassword,
    'validation_error' || 'invalid_specialty' => l10n.errorValidation,
    'forbidden' => l10n.errorForbidden,
    'profile_incomplete' => l10n.errorProfileIncomplete,
    // ADR-042: a new doctor or physiotherapist before an operator approves them.
    'clinician_pending' => l10n.errorClinicianPending,
    'invitation_not_found' => l10n.errorInvitationNotFound,
    'invitation_expired' => l10n.errorInvitationExpired,
    'invitation_not_pending' => l10n.errorInvitationNotOpen,
    'already_linked' => l10n.errorAlreadyLinked,
    'too_many_invitations' => l10n.errorTooManyInvitations,
    'relationship_ended' => l10n.errorRelationshipEnded,
    'record_not_found' => l10n.errorRecordNotFound,
    'not_recorder' => l10n.errorNotRecorder,
    'date_in_future' => l10n.errorDateInFuture,
    'vital_out_of_range' => l10n.errorVitalOutOfRange(
      '${(error as ApiError).details['min']}',
      '${error.details['max']}',
    ),
    'vital_value_invalid' => l10n.errorVitalValueInvalid,
    'measured_in_future' => l10n.errorMeasuredInFuture,
    'file_too_large' => l10n.errorFileTooLarge,
    'file_empty' => l10n.errorFileEmpty,
    'unsupported_file_type' => l10n.errorUnsupportedFileType,
    'document_limit_reached' => l10n.errorDocumentLimitReached,
    'file_unavailable' => l10n.errorFileUnavailable,
    // M4: medications, reminders and answers.
    'not_prescriber' => l10n.errorNotPrescriber,
    'medication_stopped' => l10n.errorMedicationStopped,
    'medication_not_found' => l10n.errorMedicationNotFound,
    'reminder_not_found' => l10n.errorReminderNotFound,
    'end_date_in_past' => l10n.errorEndDateInPast,
    'already_answered' => l10n.errorAlreadyAnswered,
    'outside_answer_window' => l10n.errorOutsideAnswerWindow,
    'not_an_occurrence' || 'source_not_found' => l10n.errorDoseNotFound,
    // M5: the catalog and the safety check.
    'product_not_found' => l10n.errorProductNotFound,
    'medication_already_linked' => l10n.errorMedicationAlreadyLinked,
    'reason_required' => l10n.errorReasonRequired,
    'safety_check_stale' ||
    'safety_check_not_found' ||
    'safety_check_decided' => l10n.errorSafetyCheckStale,
    // M6: referrals and rehabilitation.
    'invalid_transition' ||
    'referral_not_accepted' ||
    'plan_exists' => l10n.errorInvalidTransition,
    'referral_already_open' => l10n.errorReferralAlreadyOpen,
    'plan_closed' => l10n.errorPlanClosed,
    'exercise_ended' => l10n.errorExerciseEnded,
    'physiotherapist_not_available' => l10n.errorPhysiotherapistNotAvailable,
    'unknown_document' ||
    'document_not_proposed' ||
    'document_not_shared' => l10n.errorDocumentNotShared,
    'exercise_not_found' ||
    'plan_not_found' ||
    'report_not_found' => l10n.errorRecordNotFound,
    // M7: instructions.
    'referral_not_for_patient' => l10n.errorInvalidTransition,
    'instruction_not_delivered' ||
    'instruction_not_draft' ||
    'voice_not_failed' ||
    'no_draft' ||
    'no_transcript' ||
    'not_voice_instruction' => l10n.errorInvalidTransition,
    'voice_not_configured' => l10n.errorVoiceNotConfigured,
    'voice_processing' => l10n.errorVoiceProcessing,
    'audio_too_long' => l10n.errorAudioTooLong,
    'audio_deleted' => l10n.errorAudioDeleted,
    'unsupported_audio' => l10n.errorUnsupportedFileType,
    _ => l10n.errorUnknown,
  };
}
