import 'dart:convert';
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:dio/io.dart';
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

/// The certificate (PEM, base64-encoded) of the demo network's own certificate
/// authority, made by `python -m app.lan_cert` on the server laptop. The release
/// build passes it with --dart-define=API_CA_CERT=...; empty means the phone's
/// usual trusted authorities (development against http://10.0.2.2).
const apiCaCert = String.fromEnvironment('API_CA_CERT');

/// How long an unused connection to the server is kept for the next request.
///
/// It must be shorter than the server's keep-alive time (uvicorn closes an
/// idle connection after 5 seconds). Dart's default is 15 seconds, and over
/// HTTPS it does not notice that the server closed the connection: a request
/// made 5 to 15 seconds after the previous one was sent on a dead connection
/// and failed with "Cannot reach the server", while a retry worked (phone
/// test, 2026-12-25).
const apiIdleTimeout = Duration(seconds: 3);

/// The HTTP adapter for the real server. With an authority ([caBase64], the
/// demo network's own), it trusts only that authority, so the app accepts the
/// laptop's HTTPS certificate and nothing else (not even public authorities);
/// without one, the phone's usual trusted authorities. Either way idle
/// connections are dropped after [apiIdleTimeout].
IOHttpClientAdapter apiHttpAdapter(String caBase64) {
  SecurityContext? context;
  if (caBase64.isNotEmpty) {
    context = SecurityContext(withTrustedRoots: false)
      ..setTrustedCertificatesBytes(base64Decode(caBase64));
  }
  return IOHttpClientAdapter(
    createHttpClient: () =>
        HttpClient(context: context)..idleTimeout = apiIdleTimeout,
  );
}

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
  dio.httpClientAdapter =
      ref.watch(httpAdapterProvider) ?? apiHttpAdapter(apiCaCert);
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
