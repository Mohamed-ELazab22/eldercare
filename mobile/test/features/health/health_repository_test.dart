import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:eldercare/features/health/health_repository.dart';
import 'package:flutter_test/flutter_test.dart';

/// Answers every request with a fixed status and JSON body, or throws [error].
class FakeAdapter implements HttpClientAdapter {
  FakeAdapter({this.status = 200, this.body = const {}, this.error});
  final int status;
  final Map<String, dynamic> body;
  final Object? error;

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    if (error != null) throw error!;
    return ResponseBody.fromString(
      jsonEncode(body),
      status,
      headers: {
        Headers.contentTypeHeader: [Headers.jsonContentType],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

HealthRepository repoWith(FakeAdapter adapter) {
  final dio = Dio(BaseOptions(baseUrl: 'http://test/api/v1'))
    ..httpClientAdapter = adapter;
  return HealthRepository(dio);
}

void main() {
  test('200 with status ok -> HealthOk with version', () async {
    final repo = repoWith(
      FakeAdapter(body: {'status': 'ok', 'database': 'ok', 'version': '0.1.0'}),
    );

    final status = await repo.check();

    expect(status, isA<HealthOk>());
    expect((status as HealthOk).version, '0.1.0');
  });

  test('503 service_unavailable -> HealthDatabaseDown', () async {
    final repo = repoWith(
      FakeAdapter(
        status: 503,
        body: {
          'error': {
            'code': 'service_unavailable',
            'message': 'The database is not reachable.',
            'details': {'database': 'unavailable'},
          },
        },
      ),
    );

    expect(await repo.check(), isA<HealthDatabaseDown>());
  });

  test('connection failure -> HealthUnreachable', () async {
    final repo = repoWith(FakeAdapter(error: const SocketException('refused')));

    expect(await repo.check(), isA<HealthUnreachable>());
  });

  test('unexpected 500 -> HealthUnreachable', () async {
    final repo = repoWith(
      FakeAdapter(
        status: 500,
        body: {
          'error': {'code': 'internal_error', 'message': 'x', 'details': {}},
        },
      ),
    );

    expect(await repo.check(), isA<HealthUnreachable>());
  });
}
