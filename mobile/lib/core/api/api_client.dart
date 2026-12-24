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

/// An HTTP adapter that trusts only the given authority, so the app accepts the
/// laptop's HTTPS certificate and nothing else (not even public authorities).
/// Returns null when no authority is given.
HttpClientAdapter? trustedAuthorityAdapter(String caBase64) {
  if (caBase64.isEmpty) return null;
  final context = SecurityContext(withTrustedRoots: false)
    ..setTrustedCertificatesBytes(base64Decode(caBase64));
  return IOHttpClientAdapter(
    createHttpClient: () => HttpClient(context: context),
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
  final adapter =
      ref.watch(httpAdapterProvider) ?? trustedAuthorityAdapter(apiCaCert);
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
