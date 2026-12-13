import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../auth/auth_interceptor.dart';
import '../auth/session_manager.dart';
import '../auth/token_storage.dart';

/// Backend base URL. Override at build time:
///   flutter run --dart-define=API_BASE_URL=http://192.168.1.10:8000/api/v1
/// The default 10.0.2.2 is how the Android emulator reaches the host computer.
const apiBaseUrl = String.fromEnvironment(
  'API_BASE_URL',
  defaultValue: 'http://10.0.2.2:8000/api/v1',
);

/// Tests replace this with a fake server; null means real HTTP.
final httpAdapterProvider = Provider<HttpClientAdapter?>((ref) => null);

Dio _createDio(Ref ref) {
  final dio = Dio(
    BaseOptions(
      baseUrl: apiBaseUrl,
      connectTimeout: const Duration(seconds: 5),
      receiveTimeout: const Duration(seconds: 10),
      responseType: ResponseType.json,
    ),
  );
  final adapter = ref.watch(httpAdapterProvider);
  if (adapter != null) dio.httpClientAdapter = adapter;
  return dio;
}

/// A Dio without authentication, used only by [SessionManager] to refresh tokens.
final plainDioProvider = Provider<Dio>(_createDio);

final sessionManagerProvider = Provider<SessionManager>(
  (ref) => SessionManager(
    storage: ref.watch(tokenStorageProvider),
    dio: ref.watch(plainDioProvider),
  ),
);

/// The Dio every feature uses: it sends the access token and refreshes it when needed.
final dioProvider = Provider<Dio>((ref) {
  final dio = _createDio(ref);
  dio.interceptors.add(AuthInterceptor(ref.watch(sessionManagerProvider), dio));
  return dio;
});
