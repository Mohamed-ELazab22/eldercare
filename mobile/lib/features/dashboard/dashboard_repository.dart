import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_client.dart';
import '../../core/api/api_error.dart';
import '../auth/auth_controller.dart';
import 'dashboard_models.dart';

class DashboardRepository {
  DashboardRepository(this._dio);

  final Dio _dio;

  Future<DoctorDashboard> doctor() => callApi(() async {
    final r = await _dio.get<Map<String, dynamic>>('/dashboard/doctor');
    return DoctorDashboard.fromJson(r.data!);
  });

  Future<FollowUpList> followUp() => callApi(() async {
    final r = await _dio.get<Map<String, dynamic>>(
      '/dashboard/doctor/follow-up',
    );
    return FollowUpList.fromJson(r.data!);
  });

  Future<PhysiotherapistDashboard> physiotherapist() => callApi(() async {
    final r = await _dio.get<Map<String, dynamic>>(
      '/dashboard/physiotherapist',
    );
    return PhysiotherapistDashboard.fromJson(r.data!);
  });
}

final dashboardRepositoryProvider = Provider<DashboardRepository>(
  (ref) => DashboardRepository(ref.watch(dioProvider)),
);

void _signedIn(Ref ref) {
  if (ref.watch(authControllerProvider) is! SignedIn) {
    throw const ApiError('not_authenticated');
  }
}

final doctorDashboardProvider = FutureProvider.autoDispose<DoctorDashboard>((
  ref,
) {
  _signedIn(ref);
  return ref.watch(dashboardRepositoryProvider).doctor();
}, retry: (_, _) => null);

final doctorFollowUpProvider = FutureProvider.autoDispose<FollowUpList>((ref) {
  _signedIn(ref);
  return ref.watch(dashboardRepositoryProvider).followUp();
}, retry: (_, _) => null);

final physiotherapistDashboardProvider =
    FutureProvider.autoDispose<PhysiotherapistDashboard>((ref) {
      _signedIn(ref);
      return ref.watch(dashboardRepositoryProvider).physiotherapist();
    }, retry: (_, _) => null);
