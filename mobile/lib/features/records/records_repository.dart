import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_client.dart';
import '../../core/api/api_error.dart';
import '../auth/auth_controller.dart';
import 'records_models.dart';

/// Medical records of one patient (FR-019–FR-025).
///
/// Every rule (who may read, add, edit or delete) is checked by the backend.
/// The app hides buttons the user cannot use, but that is only for comfort.
class RecordsRepository {
  RecordsRepository(this._dio);

  final Dio _dio;

  String _base(String patientId) => '/patients/$patientId';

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

  // --- history, diagnoses, allergies ----------------------------------------

  Future<List<HistoryEntry>> history(String patientId) =>
      _list('${_base(patientId)}/history', HistoryEntry.fromJson);

  /// [entryId] null adds a new entry; otherwise edits it (PATCH: only the
  /// keys in [body] change, a null value clears an optional field).
  Future<HistoryEntry> saveHistory(
    String patientId,
    Map<String, dynamic> body, {
    String? entryId,
  }) => entryId == null
      ? _send(
          'POST',
          '${_base(patientId)}/history',
          body,
          HistoryEntry.fromJson,
        )
      : _send(
          'PATCH',
          '${_base(patientId)}/history/$entryId',
          body,
          HistoryEntry.fromJson,
        );

  Future<List<Diagnosis>> diagnoses(String patientId) =>
      _list('${_base(patientId)}/diagnoses', Diagnosis.fromJson);

  Future<Diagnosis> saveDiagnosis(
    String patientId,
    Map<String, dynamic> body, {
    String? entryId,
  }) => entryId == null
      ? _send('POST', '${_base(patientId)}/diagnoses', body, Diagnosis.fromJson)
      : _send(
          'PATCH',
          '${_base(patientId)}/diagnoses/$entryId',
          body,
          Diagnosis.fromJson,
        );

  Future<List<Allergy>> allergies(String patientId) =>
      _list('${_base(patientId)}/allergies', Allergy.fromJson);

  Future<Allergy> saveAllergy(
    String patientId,
    Map<String, dynamic> body, {
    String? entryId,
  }) => entryId == null
      ? _send('POST', '${_base(patientId)}/allergies', body, Allergy.fromJson)
      : _send(
          'PATCH',
          '${_base(patientId)}/allergies/$entryId',
          body,
          Allergy.fromJson,
        );

  // --- vital signs ------------------------------------------------------------

  /// Latest first. [days] limits to the last 1–90 days (the chart uses 7, 30
  /// or 90); the server returns at most [limit] items per page.
  Future<VitalPage> vitals(
    String patientId, {
    VitalType? type,
    int? days,
    int limit = 500,
    int offset = 0,
  }) => callApi(() async {
    final response = await _dio.get<Map<String, dynamic>>(
      '${_base(patientId)}/vitals',
      queryParameters: {
        'vital_type': ?type?.apiName,
        'days': ?days,
        'limit': limit,
        'offset': offset,
      },
    );
    final data = response.data!;
    return VitalPage([
      for (final item in data['items'] as List)
        VitalSign.fromJson(item as Map<String, dynamic>),
    ], data['total'] as int);
  });

  /// [entryId] null adds a reading; otherwise corrects its value and time.
  Future<VitalSign> saveVital(
    String patientId, {
    VitalType? type,
    required Map<String, num> value,
    required DateTime measuredAt,
    String? entryId,
  }) {
    final body = {
      'vital_type': ?(entryId == null ? type!.apiName : null),
      'value': value,
      // Always UTC with an offset; the server refuses times without one.
      'measured_at': measuredAt.toUtc().toIso8601String(),
    };
    return entryId == null
        ? _send('POST', '${_base(patientId)}/vitals', body, VitalSign.fromJson)
        : _send(
            'PATCH',
            '${_base(patientId)}/vitals/$entryId',
            body,
            VitalSign.fromJson,
          );
  }

  Future<void> deleteVital(String patientId, String entryId) =>
      callApi(() => _dio.delete<void>('${_base(patientId)}/vitals/$entryId'));

  // --- documents --------------------------------------------------------------

  Future<List<MedicalDocument>> documents(String patientId) =>
      _list('${_base(patientId)}/documents', MedicalDocument.fromJson);

  /// Sends [file] (see DocumentFiles.multipartFor). [onProgress] gets a
  /// value from 0 to 1.
  Future<MedicalDocument> uploadDocument(
    String patientId, {
    required String title,
    required MultipartFile file,
    void Function(double progress)? onProgress,
  }) => callApi(() async {
    final form = FormData.fromMap({'title': title, 'file': file});
    final response = await _dio.post<Map<String, dynamic>>(
      '${_base(patientId)}/documents',
      data: form,
      options: Options(sendTimeout: const Duration(minutes: 2)),
      onSendProgress: (sent, total) {
        if (total > 0) onProgress?.call(sent / total);
      },
    );
    return MedicalDocument.fromJson(response.data!);
  });

  /// The file's bytes (at most 10 MB). The screen saves them with
  /// DocumentFiles.save, in the app's private temporary folder only.
  Future<Uint8List> downloadDocument(String documentId) => callApi(() async {
    final response = await _dio.get<List<int>>(
      '/documents/$documentId/download',
      options: Options(
        responseType: ResponseType.bytes,
        receiveTimeout: const Duration(minutes: 2),
      ),
    );
    return Uint8List.fromList(response.data!);
  });

  Future<void> deleteDocument(String documentId) =>
      callApi(() => _dio.delete<void>('/documents/$documentId'));
}

final recordsRepositoryProvider = Provider<RecordsRepository>(
  (ref) => RecordsRepository(ref.watch(dioProvider)),
);

// The providers below hold one patient's records. They are autoDispose, so
// they are thrown away when no screen shows them (and after logout). They
// never retry by themselves: the screen shows an error with a retry button.
// Screens call `ref.invalidate(...)` after a change.

void _signedIn(Ref ref) {
  if (ref.watch(authControllerProvider) is! SignedIn) {
    throw const ApiError('not_authenticated');
  }
}

final historyProvider = FutureProvider.autoDispose
    .family<List<HistoryEntry>, String>((ref, patientId) {
      _signedIn(ref);
      return ref.watch(recordsRepositoryProvider).history(patientId);
    }, retry: (_, _) => null);

final diagnosesProvider = FutureProvider.autoDispose
    .family<List<Diagnosis>, String>((ref, patientId) {
      _signedIn(ref);
      return ref.watch(recordsRepositoryProvider).diagnoses(patientId);
    }, retry: (_, _) => null);

final allergiesProvider = FutureProvider.autoDispose
    .family<List<Allergy>, String>((ref, patientId) {
      _signedIn(ref);
      return ref.watch(recordsRepositoryProvider).allergies(patientId);
    }, retry: (_, _) => null);

/// One vital-sign type over the last [days] days, for the list and the chart.
typedef VitalsQuery = ({String patientId, VitalType type, int days});

final vitalsProvider = FutureProvider.autoDispose
    .family<VitalPage, VitalsQuery>((ref, query) {
      _signedIn(ref);
      return ref
          .watch(recordsRepositoryProvider)
          .vitals(query.patientId, type: query.type, days: query.days);
    }, retry: (_, _) => null);

final documentsProvider = FutureProvider.autoDispose
    .family<List<MedicalDocument>, String>((ref, patientId) {
      _signedIn(ref);
      return ref.watch(recordsRepositoryProvider).documents(patientId);
    }, retry: (_, _) => null);
