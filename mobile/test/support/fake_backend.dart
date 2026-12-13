import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:eldercare/core/api/api_client.dart';
import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/core/auth/token_storage.dart';
import 'package:flutter_riverpod/misc.dart' show Override;

/// One fake HTTP answer.
class FakeResponse {
  const FakeResponse(this.status, [this.body]);
  final int status;
  final Object? body;

  /// The backend's standard error body.
  factory FakeResponse.error(
    int status,
    String code, [
    Map<String, dynamic> details = const {},
  ]) => FakeResponse(status, {
    'error': {'code': code, 'message': 'x', 'details': details},
  });
}

typedef FakeHandler = FutureOr<FakeResponse> Function(RequestOptions request);

/// A scripted backend: `backend.on('POST', '/auth/login', (r) => ...)`.
/// Records every request, so tests can check what the app sent.
class FakeBackend implements HttpClientAdapter {
  final requests = <RequestOptions>[];
  final _handlers = <String, FakeHandler>{};

  void on(String method, String path, FakeHandler handler) =>
      _handlers['$method $path'] = handler;

  /// Requests to one path, for example `calls('/auth/refresh')`.
  List<RequestOptions> calls(String path) =>
      requests.where((r) => r.path == path).toList();

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    requests.add(options);
    final handler = _handlers['${options.method} ${options.path}'];
    final response = handler == null
        ? FakeResponse.error(404, 'not_found')
        : await handler(options);
    return ResponseBody.fromString(
      response.body == null ? '' : jsonEncode(response.body),
      response.status,
      headers: {
        Headers.contentTypeHeader: [Headers.jsonContentType],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

/// Token storage kept in memory instead of the phone's secure storage.
class MemoryTokenStorage implements TokenStorage {
  MemoryTokenStorage([this.session]);
  Session? session;

  @override
  Future<Session?> read() async => session;

  @override
  Future<void> save(Session session) async => this.session = session;

  @override
  Future<void> clear() async => session = null;
}

/// Provider overrides that point the whole app at [backend] and [storage].
List<Override> fakeServer(FakeBackend backend, TokenStorage storage) => [
  httpAdapterProvider.overrideWithValue(backend),
  tokenStorageProvider.overrideWithValue(storage),
];

Map<String, dynamic> userJson(UserRole role, {String id = 'u1'}) => {
  'id': id,
  'email': '${role.apiName}@example.test',
  'role': role.apiName,
};

/// A token response as the backend returns it.
Map<String, dynamic> tokensJson(
  String access,
  String refresh, {
  UserRole role = UserRole.patient,
}) => {
  'access_token': access,
  'refresh_token': refresh,
  'token_type': 'bearer',
  'expires_in': 900,
  'user': userJson(role),
};

Session session(
  String access,
  String refresh, {
  UserRole role = UserRole.patient,
}) => Session.fromJson(tokensJson(access, refresh, role: role));

/// The bearer token a request was sent with.
String? bearer(RequestOptions r) =>
    (r.headers['Authorization'] as String?)?.replaceFirst('Bearer ', '');
