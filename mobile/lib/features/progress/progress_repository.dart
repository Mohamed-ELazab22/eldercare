import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_client.dart';
import '../../core/api/api_error.dart';
import '../auth/auth_controller.dart';
import 'progress_models.dart';

/// Where the progress comes from: a doctor asks by patient, a
/// physiotherapist by their accepted referral (they never use patient-wide
/// endpoints, BR-003).
sealed class ProgressSource {
  const ProgressSource();
  String get path;
}

class PatientSource extends ProgressSource {
  const PatientSource(this.patientId);
  final String patientId;
  @override
  String get path => '/patients/$patientId/progress';
  @override
  bool operator ==(Object other) =>
      other is PatientSource && other.patientId == patientId;
  @override
  int get hashCode => patientId.hashCode;
}

class ReferralSource extends ProgressSource {
  const ReferralSource(this.referralId);
  final String referralId;
  @override
  String get path => '/referrals/$referralId/progress';
  @override
  bool operator ==(Object other) =>
      other is ReferralSource && other.referralId == referralId;
  @override
  int get hashCode => referralId.hashCode;
}

class ProgressRepository {
  ProgressRepository(this._dio);

  final Dio _dio;

  Future<PatientProgress> load(ProgressSource source) => callApi(() async {
    final r = await _dio.get<Map<String, dynamic>>(source.path);
    return PatientProgress.fromJson(r.data!);
  });
}

final progressRepositoryProvider = Provider<ProgressRepository>(
  (ref) => ProgressRepository(ref.watch(dioProvider)),
);

final progressProvider = FutureProvider.autoDispose
    .family<PatientProgress, ProgressSource>((ref, source) {
      if (ref.watch(authControllerProvider) is! SignedIn) {
        throw const ApiError('not_authenticated');
      }
      return ref.watch(progressRepositoryProvider).load(source);
    }, retry: (_, _) => null);
