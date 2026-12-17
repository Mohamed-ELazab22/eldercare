import 'dart:async';

import 'package:dio/dio.dart';
import 'package:eldercare/core/api/api_client.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/fake_backend.dart';

/// Tests for token sending and automatic refresh (AuthInterceptor + SessionManager).
void main() {
  late FakeBackend backend;
  late MemoryTokenStorage storage;
  late ProviderContainer container;
  late Dio dio;

  setUp(() async {
    backend = FakeBackend();
    storage = MemoryTokenStorage(session('access-1', 'refresh-1'));
    container = ProviderContainer(overrides: fakeServer(backend, storage));
    addTearDown(container.dispose);
    await container.read(sessionManagerProvider).restore();
    dio = container.read(dioProvider);
  });

  /// GET /profiles/me: 200 for access-2, 401 invalid_token for anything else.
  void profileAcceptsOnly(String token) {
    backend.on(
      'GET',
      '/profiles/me',
      (r) => bearer(r) == token
          ? const FakeResponse(200, {'ok': true})
          : FakeResponse.error(401, 'invalid_token'),
    );
  }

  test('sends the access token with every request', () async {
    profileAcceptsOnly('access-1');

    await dio.get<void>('/profiles/me');

    expect(bearer(backend.requests.single), 'access-1');
  });

  test('on 401 it refreshes once, saves the new tokens and repeats the '
      'request', () async {
    profileAcceptsOnly('access-2');
    backend.on(
      'POST',
      '/auth/refresh',
      (_) => FakeResponse(200, tokensJson('access-2', 'refresh-2')),
    );

    final response = await dio.get<Map<String, dynamic>>('/profiles/me');

    expect(response.data, {'ok': true});
    expect(backend.calls('/auth/refresh').single.data, {
      'refresh_token': 'refresh-1',
    });
    expect(
      backend.calls('/auth/refresh').single.headers['Authorization'],
      isNull,
    );
    expect(storage.session?.accessToken, 'access-2');
    expect(storage.session?.refreshToken, 'refresh-2');
  });

  test('requests failing at the same time share ONE refresh', () async {
    // Sending the same refresh token twice would make the server revoke
    // every session (reuse detection), so this matters.
    profileAcceptsOnly('access-2');
    final release = Completer<void>();
    backend.on('POST', '/auth/refresh', (_) async {
      await release.future; // hold the refresh until all requests have failed
      return FakeResponse(200, tokensJson('access-2', 'refresh-2'));
    });

    final results = Future.wait([
      for (var i = 0; i < 3; i++) dio.get<void>('/profiles/me'),
    ]);
    await pumpEventQueue();
    release.complete();
    final responses = await results;

    expect(responses.map((r) => r.statusCode), [200, 200, 200]);
    expect(backend.calls('/auth/refresh'), hasLength(1));
  });

  test('a request that failed after another refresh finished reuses the new '
      'token without refreshing again', () async {
    profileAcceptsOnly('access-2');
    backend.on(
      'POST',
      '/auth/refresh',
      (_) => FakeResponse(200, tokensJson('access-2', 'refresh-2')),
    );
    await dio.get<void>('/profiles/me'); // first refresh

    // Simulate a request that was sent with the old token.
    final late = await dio.get<void>(
      '/profiles/me',
      options: Options(headers: {'Authorization': 'Bearer access-1'}),
    );

    expect(late.statusCode, 200);
    expect(backend.calls('/auth/refresh'), hasLength(1));
  });

  test('refresh refused (401): session ends, tokens are deleted, and the '
      'original error is returned', () async {
    profileAcceptsOnly('never');
    backend.on(
      'POST',
      '/auth/refresh',
      (_) => FakeResponse.error(401, 'refresh_token_reused'),
    );
    var ended = false;
    container.read(sessionManagerProvider).onSessionEnded = () => ended = true;

    await expectLater(
      dio.get<void>('/profiles/me'),
      throwsA(
        isA<DioException>().having(
          (e) => e.response?.statusCode,
          'status',
          401,
        ),
      ),
    );
    expect(ended, isTrue);
    expect(storage.session, isNull);
    expect(container.read(sessionManagerProvider).current, isNull);
  });

  test('network error during refresh keeps the session', () async {
    profileAcceptsOnly('never');
    backend.on(
      'POST',
      '/auth/refresh',
      (r) => throw DioException.connectionError(
        requestOptions: r,
        reason: 'offline',
      ),
    );

    await expectLater(
      dio.get<void>('/profiles/me'),
      throwsA(isA<DioException>()),
    );
    expect(storage.session?.refreshToken, 'refresh-1');
  });

  test('a request is repeated at most once', () async {
    profileAcceptsOnly('never'); // still 401 after the refresh
    backend.on(
      'POST',
      '/auth/refresh',
      (_) => FakeResponse(200, tokensJson('access-2', 'refresh-2')),
    );

    await expectLater(
      dio.get<void>('/profiles/me'),
      throwsA(isA<DioException>()),
    );
    expect(backend.calls('/profiles/me'), hasLength(2));
    expect(backend.calls('/auth/refresh'), hasLength(1));
  });

  test(
    'a file upload is sent again after the refresh (fresh FormData)',
    () async {
      // A FormData can be sent only once; without a copy the repeat would fail
      // with "already finalized" and the upload would be lost.
      backend.on(
        'POST',
        '/patients/p1/documents',
        (r) => bearer(r) == 'access-2'
            ? const FakeResponse(201, {'ok': true})
            : FakeResponse.error(401, 'invalid_token'),
      );
      backend.on(
        'POST',
        '/auth/refresh',
        (_) => FakeResponse(200, tokensJson('access-2', 'refresh-2')),
      );
      final form = FormData.fromMap({
        'title': 'Report',
        'file': MultipartFile.fromBytes([37, 80, 68, 70], filename: 'r.pdf'),
      });

      final response = await dio.post<Map<String, dynamic>>(
        '/patients/p1/documents',
        data: form,
      );

      expect(response.data, {'ok': true});
      final calls = backend.calls('/patients/p1/documents');
      expect(calls, hasLength(2));
      final resent = calls.last.data as FormData;
      expect(resent, isNot(same(form)));
      expect(resent.fields.single.value, 'Report');
      expect(resent.files.single.value.filename, 'r.pdf');
    },
  );

  test('401 from login does not trigger a refresh', () async {
    backend.on(
      'POST',
      '/auth/login',
      (_) => FakeResponse.error(401, 'invalid_credentials'),
    );

    await expectLater(
      dio.post<void>(
        '/auth/login',
        data: {},
        options: Options(extra: {'skipAuth': true}),
      ),
      throwsA(isA<DioException>()),
    );
    expect(backend.calls('/auth/refresh'), isEmpty);
    expect(
      backend.calls('/auth/login').single.headers['Authorization'],
      isNull,
    );
  });
}
