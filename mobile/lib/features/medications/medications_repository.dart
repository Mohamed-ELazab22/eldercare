import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_client.dart';
import '../../core/api/api_error.dart';
import '../auth/auth_controller.dart';
import 'medications_models.dart';

/// Medications, personal reminders, occurrences and adherence (FR-027–FR-037).
///
/// Every rule (who may read, prescribe, edit, stop or answer) is checked by
/// the backend. The app hides buttons the user cannot use, but that is only
/// for comfort.
class MedicationsRepository {
  MedicationsRepository(this._dio);

  final Dio _dio;

  Future<T> _send<T>(
    String method,
    String path,
    Map<String, dynamic> body,
    T Function(Map<String, dynamic>) fromJson,
  ) => callApi(() async {
    final response = await _dio.request<Map<String, dynamic>>(
      path,
      data: body,
      options: Options(method: method),
    );
    return fromJson(response.data!);
  });

  Future<List<T>> _list<T>(
    String path,
    T Function(Map<String, dynamic>) fromJson,
  ) => callApi(() async {
    final response = await _dio.get<Map<String, dynamic>>(path);
    return [
      for (final item in response.data!['items'] as List)
        fromJson(item as Map<String, dynamic>),
    ];
  });

  // --- doctor medications -----------------------------------------------------

  /// Every doctor's medications for the patient, active first.
  Future<List<DoctorMedication>> medications(String patientId) =>
      _list('/patients/$patientId/medications', DoctorMedication.fromJson);

  /// Doctors only. [body]: catalog_product_id or entered_name, dosage,
  /// instructions, schedule, and safety_check_id (a check decided
  /// "proceeded"). `safety_check_stale` (409): run the check again.
  Future<DoctorMedication> addMedication(
    String patientId,
    Map<String, dynamic> body,
  ) => _send(
    'POST',
    '/patients/$patientId/medications',
    body,
    DoctorMedication.fromJson,
  );

  /// The prescribing doctor only. PATCH: only the keys in [body] change (the
  /// name cannot change). A new schedule applies from now on.
  Future<DoctorMedication> editMedication(
    String patientId,
    String medicationId,
    Map<String, dynamic> body,
  ) => _send(
    'PATCH',
    '/patients/$patientId/medications/$medicationId',
    body,
    DoctorMedication.fromJson,
  );

  Future<DoctorMedication> stopMedication(
    String patientId,
    String medicationId, {
    String? reason,
  }) => _send('POST', '/patients/$patientId/medications/$medicationId/stop', {
    'reason': reason,
  }, DoctorMedication.fromJson);

  /// Links a free-text medication to a catalog product, once, by its
  /// prescriber and with a check run for this medication.
  Future<DoctorMedication> linkProduct(
    String patientId,
    String medicationId, {
    required String productId,
    required String checkId,
  }) => _send(
    'POST',
    '/patients/$patientId/medications/$medicationId/link-product',
    {'catalog_product_id': productId, 'safety_check_id': checkId},
    DoctorMedication.fromJson,
  );

  /// For a doctor: the reminders this patient shares (patient-reported,
  /// unverified).
  Future<List<PersonalReminder>> sharedReminders(String patientId) => _list(
    '/patients/$patientId/personal-reminders',
    PersonalReminder.fromJson,
  );

  // --- the patient's own reminders -------------------------------------------

  Future<List<PersonalReminder>> myReminders() =>
      _list('/personal-reminders', PersonalReminder.fromJson);

  /// [body]: medication_name, catalog_product_id (optional link),
  /// dosage_note, schedule, shared_with_doctors.
  Future<PersonalReminder> addReminder(Map<String, dynamic> body) =>
      _send('POST', '/personal-reminders', body, PersonalReminder.fromJson);

  Future<PersonalReminder> editReminder(
    String reminderId,
    Map<String, dynamic> body,
  ) => _send(
    'PATCH',
    '/personal-reminders/$reminderId',
    body,
    PersonalReminder.fromJson,
  );

  Future<void> deleteReminder(String reminderId) =>
      callApi(() => _dio.delete<void>('/personal-reminders/$reminderId'));

  // --- occurrences and answers -----------------------------------------------

  /// The patient's own occurrences in [from, to) (at most 31 days).
  Future<OccurrenceList> occurrences(DateTime from, DateTime to) =>
      callApi(() async {
        final response = await _dio.get<Map<String, dynamic>>(
          '/me/occurrences',
          queryParameters: {
            'from': from.toUtc().toIso8601String(),
            'to': to.toUtc().toIso8601String(),
          },
        );
        return OccurrenceList.fromJson(response.data!);
      });

  /// Taken or Skipped for one occurrence. [clientOperationId] is made once
  /// per answer and sent again on a retry, so the server never saves two
  /// answers (it returns the saved one, 200). A different answer for a dose
  /// that already has one fails with `already_answered` (409).
  Future<Answer> recordAnswer(
    Occurrence occurrence,
    AnswerResponse response, {
    required String clientOperationId,
  }) => _send('POST', '/adherence/medications', {
    'source_type': occurrence.sourceType.apiName,
    'source_id': occurrence.sourceId,
    'scheduled_at': occurrence.scheduledAt.toUtc().toIso8601String(),
    'response': response.name,
    'client_operation_id': clientOperationId,
  }, Answer.fromJson);

  /// The last 7 or 30 days. Doctors get shared reminders only.
  Future<AdherenceSummary> adherence(String patientId, {required int days}) =>
      callApi(() async {
        final response = await _dio.get<Map<String, dynamic>>(
          '/patients/$patientId/adherence',
          queryParameters: {'days': days},
        );
        return AdherenceSummary.fromJson(response.data!);
      });
}

final medicationsRepositoryProvider = Provider<MedicationsRepository>(
  (ref) => MedicationsRepository(ref.watch(dioProvider)),
);

// The providers below are autoDispose (thrown away when no screen shows them,
// and after logout) and never retry by themselves: the screen shows an error
// with a retry button. Screens call `ref.invalidate(...)` after a change.

void _signedIn(Ref ref) {
  if (ref.watch(authControllerProvider) is! SignedIn) {
    throw const ApiError('not_authenticated');
  }
}

final medicationsProvider = FutureProvider.autoDispose
    .family<List<DoctorMedication>, String>((ref, patientId) {
      _signedIn(ref);
      return ref.watch(medicationsRepositoryProvider).medications(patientId);
    }, retry: (_, _) => null);

final sharedRemindersProvider = FutureProvider.autoDispose
    .family<List<PersonalReminder>, String>((ref, patientId) {
      _signedIn(ref);
      return ref
          .watch(medicationsRepositoryProvider)
          .sharedReminders(patientId);
    }, retry: (_, _) => null);

final myRemindersProvider = FutureProvider.autoDispose<List<PersonalReminder>>((
  ref,
) {
  _signedIn(ref);
  return ref.watch(medicationsRepositoryProvider).myReminders();
}, retry: (_, _) => null);

typedef AdherenceQuery = ({String patientId, int days});

final adherenceProvider = FutureProvider.autoDispose
    .family<AdherenceSummary, AdherenceQuery>((ref, query) {
      _signedIn(ref);
      return ref
          .watch(medicationsRepositoryProvider)
          .adherence(query.patientId, days: query.days);
    }, retry: (_, _) => null);
