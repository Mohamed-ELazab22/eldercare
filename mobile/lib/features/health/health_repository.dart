import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_client.dart';

/// The three things the health screen can show.
sealed class HealthStatus {
  const HealthStatus();
}

class HealthOk extends HealthStatus {
  const HealthOk(this.version);
  final String version;
}

/// The backend answered, but reported that its database is unavailable (HTTP 503).
class HealthDatabaseDown extends HealthStatus {
  const HealthDatabaseDown();
}

/// No usable answer from the backend (offline, wrong address, server stopped, ...).
class HealthUnreachable extends HealthStatus {
  const HealthUnreachable();
}

class HealthRepository {
  HealthRepository(this._dio);
  final Dio _dio;

  /// Calls GET /health. Never throws: every outcome becomes a [HealthStatus].
  Future<HealthStatus> check() async {
    try {
      final response = await _dio.get<Map<String, dynamic>>('/health');
      final data = response.data;
      if (data != null && data['status'] == 'ok') {
        return HealthOk(data['version'] as String? ?? '?');
      }
      return const HealthUnreachable();
    } on DioException catch (e) {
      // Standard error format: {"error": {"code", "message", "details"}}
      final body = e.response?.data;
      if (e.response?.statusCode == 503 &&
          body is Map &&
          body['error'] is Map &&
          (body['error'] as Map)['code'] == 'service_unavailable') {
        return const HealthDatabaseDown();
      }
      return const HealthUnreachable();
    }
  }
}

final healthRepositoryProvider = Provider<HealthRepository>(
  (ref) => HealthRepository(ref.watch(dioProvider)),
);

final healthStatusProvider = FutureProvider<HealthStatus>(
  (ref) => ref.watch(healthRepositoryProvider).check(),
);
