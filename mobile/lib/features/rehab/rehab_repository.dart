import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:uuid/uuid.dart';

import '../../core/api/api_client.dart';
import '../../core/api/api_error.dart';
import '../auth/auth_controller.dart';
import 'rehab_models.dart';

/// Referrals and rehabilitation (FR-047–FR-056a).
///
/// The backend decides everything: who sees a referral, at which view, and
/// which status change is allowed now. The app only hides buttons that would
/// be refused.
class RehabRepository {
  RehabRepository(this._dio);

  final Dio _dio;

  Future<T> _get<T>(
    String path,
    T Function(Map<String, dynamic>) from, {
    Map<String, dynamic>? query,
  }) => callApi(() async {
    final response = await _dio.get<Map<String, dynamic>>(
      path,
      queryParameters: query,
    );
    return from(response.data!);
  });

  Future<T> _send<T>(
    String method,
    String path,
    Object? body,
    T Function(Map<String, dynamic>) from,
  ) => callApi(() async {
    final response = await _dio.request<Map<String, dynamic>>(
      path,
      data: body,
      options: Options(method: method),
    );
    return from(response.data!);
  });

  static List<Referral> _referrals(Map<String, dynamic> json) => [
    for (final item in json['items'] as List)
      Referral.fromJson(item as Map<String, dynamic>),
  ];

  // --- referrals ----------------------------------------------------------

  Future<List<Referral>> patientReferrals(String patientId) =>
      _get('/patients/$patientId/referrals', _referrals);

  Future<List<Referral>> myReferrals() => _get('/referrals', _referrals);

  Future<Referral> referral(String id) =>
      _get('/referrals/$id', Referral.fromJson);

  Future<Referral> createReferral(
    String patientId, {
    required String physiotherapistId,
    required String reason,
    String? goals,
    String? precautions,
    List<String> documentIds = const [],
  }) => _send('POST', '/patients/$patientId/referrals', {
    'physiotherapist_id': physiotherapistId,
    'reason': reason,
    if (goals != null && goals.isNotEmpty) 'goals': goals,
    if (precautions != null && precautions.isNotEmpty)
      'precautions': precautions,
    'document_ids': documentIds,
  }, Referral.fromJson);

  Future<Referral> consent(String id, List<String> documentIds) => _send(
    'POST',
    '/referrals/$id/consent',
    {'document_ids': documentIds},
    Referral.fromJson,
  );

  /// decline, end, cancel or accept.
  Future<Referral> act(String id, String action) =>
      _send('POST', '/referrals/$id/$action', null, Referral.fromJson);

  Future<Referral> reject(String id, String reason) => _send(
    'POST',
    '/referrals/$id/reject',
    {'reason': reason},
    Referral.fromJson,
  );

  /// A document shared with an accepted referral (physiotherapist only).
  Future<Uint8List> downloadShared(String referralId, String documentId) =>
      callApi(() async {
        final response = await _dio.get<List<int>>(
          '/referrals/$referralId/documents/$documentId/download',
          options: Options(
            responseType: ResponseType.bytes,
            receiveTimeout: const Duration(minutes: 2),
          ),
        );
        return Uint8List.fromList(response.data!);
      });

  // --- plan and exercises -------------------------------------------------

  Future<Plan> plan(String referralId) =>
      _get('/referrals/$referralId/plan', Plan.fromJson);

  Future<Plan> createPlan(String referralId, String title, String? goals) =>
      _send('POST', '/referrals/$referralId/plan', {
        'title': title,
        if (goals != null && goals.isNotEmpty) 'goals': goals,
      }, Plan.fromJson);

  Future<Plan> completePlan(String referralId, {String? finalSummary}) =>
      _send('POST', '/referrals/$referralId/plan/complete', {
        if (finalSummary != null && finalSummary.isNotEmpty)
          'final_report': {'summary': finalSummary},
      }, Plan.fromJson);

  /// [exerciseId] null adds an exercise; otherwise edits it (a new version).
  Future<Exercise> saveExercise(
    String referralId,
    Map<String, dynamic> body, {
    String? exerciseId,
  }) => exerciseId == null
      ? _send(
          'POST',
          '/referrals/$referralId/plan/exercises',
          body,
          Exercise.fromJson,
        )
      : _send(
          'PATCH',
          '/referrals/$referralId/plan/exercises/$exerciseId',
          body,
          Exercise.fromJson,
        );

  Future<Exercise> endExercise(String referralId, String exerciseId) => _send(
    'POST',
    '/referrals/$referralId/plan/exercises/$exerciseId/end',
    null,
    Exercise.fromJson,
  );

  Future<OccurrencePage> occurrences(String referralId, {int days = 1}) => _get(
    '/referrals/$referralId/plan/occurrences',
    OccurrencePage.fromJson,
    query: {'days': days},
  );

  /// The patient's exercise times from [from] to [to], across every
  /// accepted referral with an active plan (for exercise reminders).
  Future<List<UpcomingExercise>> myExerciseOccurrences(
    DateTime from,
    DateTime to,
  ) => _get(
    '/me/exercise-occurrences',
    (json) => [
      for (final i in json['items'] as List)
        UpcomingExercise.fromJson(i as Map<String, dynamic>),
    ],
    query: {
      'from': from.toUtc().toIso8601String(),
      'to': to.toUtc().toIso8601String(),
    },
  );

  /// Done (with optional pain and difficulty) or Not done. A new operation id
  /// per tap; the backend answers a repeat of the same id with the saved one.
  Future<void> answer(
    ExerciseOccurrence occurrence, {
    required bool done,
    int? pain,
    Difficulty? difficulty,
  }) => _send('POST', '/adherence/exercises', {
    'exercise_id': occurrence.exerciseId,
    'scheduled_at': occurrence.scheduledAt.toUtc().toIso8601String(),
    'response': done ? 'completed' : 'skipped',
    if (done && pain != null) 'pain_level': pain,
    if (done && difficulty != null) 'difficulty': difficulty.name,
    'client_operation_id': const Uuid().v4(),
  }, (_) {});

  // --- reports ------------------------------------------------------------

  Future<List<Report>> reports(String referralId) => _get(
    '/referrals/$referralId/reports',
    (json) => [
      for (final r in json['items'] as List)
        Report.fromJson(r as Map<String, dynamic>),
    ],
  );

  /// [reportId] null writes a new progress note; otherwise a new version.
  Future<Report> saveReport(
    String referralId,
    String summary, {
    String? observations,
    String? reportId,
  }) => _send(
    'POST',
    reportId == null
        ? '/referrals/$referralId/reports'
        : '/referrals/$referralId/reports/$reportId/versions',
    {
      'summary': summary,
      if (observations != null && observations.isNotEmpty)
        'observations': observations,
    },
    Report.fromJson,
  );

  Future<void> comment(String referralId, String reportId, String body) =>
      _send('POST', '/referrals/$referralId/reports/$reportId/comments', {
        'body': body,
      }, (_) {});
}

final rehabRepositoryProvider = Provider<RehabRepository>(
  (ref) => RehabRepository(ref.watch(dioProvider)),
);

void _signedIn(Ref ref) {
  if (ref.watch(authControllerProvider) is! SignedIn) {
    throw const ApiError('not_authenticated');
  }
}

// autoDispose: thrown away when no screen shows them (and after logout). No
// automatic retry: screens show an error with a retry button.

final patientReferralsProvider = FutureProvider.autoDispose
    .family<List<Referral>, String>((ref, patientId) {
      _signedIn(ref);
      return ref.watch(rehabRepositoryProvider).patientReferrals(patientId);
    }, retry: (_, _) => null);

final myReferralsProvider = FutureProvider.autoDispose<List<Referral>>((ref) {
  _signedIn(ref);
  return ref.watch(rehabRepositoryProvider).myReferrals();
}, retry: (_, _) => null);

final referralProvider = FutureProvider.autoDispose.family<Referral, String>((
  ref,
  id,
) {
  _signedIn(ref);
  return ref.watch(rehabRepositoryProvider).referral(id);
}, retry: (_, _) => null);

final planProvider = FutureProvider.autoDispose.family<Plan, String>((ref, id) {
  _signedIn(ref);
  return ref.watch(rehabRepositoryProvider).plan(id);
}, retry: (_, _) => null);

typedef OccurrenceQuery = ({String referralId, int days});

final occurrencesProvider = FutureProvider.autoDispose
    .family<OccurrencePage, OccurrenceQuery>((ref, q) {
      _signedIn(ref);
      return ref
          .watch(rehabRepositoryProvider)
          .occurrences(q.referralId, days: q.days);
    }, retry: (_, _) => null);

final reportsProvider = FutureProvider.autoDispose.family<List<Report>, String>(
  (ref, id) {
    _signedIn(ref);
    return ref.watch(rehabRepositoryProvider).reports(id);
  },
  retry: (_, _) => null,
);
