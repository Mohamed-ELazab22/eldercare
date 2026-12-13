import 'package:dio/dio.dart';
import 'package:eldercare/core/api/api_error.dart';
import 'package:flutter_test/flutter_test.dart';

DioException withResponse(int status, Object? body) {
  final request = RequestOptions(path: '/x');
  return DioException.badResponse(
    statusCode: status,
    requestOptions: request,
    response: Response(requestOptions: request, statusCode: status, data: body),
  );
}

void main() {
  test('reads code and status from the standard error format', () {
    final error = ApiError.fromDio(
      withResponse(409, {
        'error': {'code': 'email_taken', 'message': 'x', 'details': {}},
      }),
    );

    expect(error.code, 'email_taken');
    expect(error.statusCode, 409);
  });

  test('no response means a network error', () {
    final error = ApiError.fromDio(
      DioException.connectionError(
        requestOptions: RequestOptions(path: '/x'),
        reason: 'refused',
      ),
    );

    expect(error.code, ApiError.network);
  });

  test('a body in another format is unknown', () {
    expect(
      ApiError.fromDio(withResponse(502, '<html>')).code,
      ApiError.unknown,
    );
  });

  test('lists the fields a validation error rejected', () {
    final error = ApiError.fromDio(
      withResponse(422, {
        'error': {
          'code': 'validation_error',
          'message': 'x',
          'details': {
            'errors': [
              {
                'loc': ['body', 'email'],
                'msg': 'x',
                'type': 'value_error',
              },
              {
                'loc': ['body', 'emergency_contact', 'phone'],
                'msg': 'x',
                'type': 'value_error',
              },
            ],
          },
        },
      }),
    );

    expect(error.invalidFields, {'email', 'phone'});
  });
}
