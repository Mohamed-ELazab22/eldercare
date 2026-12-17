import 'dart:convert';

import 'package:dio/dio.dart';

/// A failed API call, read from the backend's standard error format:
/// `{"error": {"code": "...", "message": "...", "details": {...}}}`.
///
/// Screens show a translated message chosen by [code] (see error_messages.dart),
/// never the English `message` from the server.
class ApiError implements Exception {
  const ApiError(this.code, {this.statusCode, this.details = const {}});

  /// No answer from the server (offline, wrong address, timeout).
  static const network = 'network';

  /// An answer that is not in the standard error format.
  static const unknown = 'unknown';

  final String code;
  final int? statusCode;
  final Map<String, dynamic> details;

  factory ApiError.fromDio(DioException e) {
    final response = e.response;
    if (response == null) return const ApiError(network);
    final body = _decoded(response.data);
    if (body is Map && body['error'] is Map) {
      final error = body['error'] as Map;
      final details = error['details'];
      return ApiError(
        error['code'] as String? ?? unknown,
        statusCode: response.statusCode,
        details: details is Map ? details.cast<String, dynamic>() : const {},
      );
    }
    return ApiError(unknown, statusCode: response.statusCode);
  }

  /// A file download asks for raw bytes, so an error answer arrives as bytes
  /// too; read them as the JSON error body.
  static Object? _decoded(Object? data) {
    if (data is! List<int>) return data;
    try {
      return jsonDecode(utf8.decode(data));
    } on FormatException {
      return null;
    }
  }

  /// For a 422 validation error: the names of the fields that were rejected,
  /// for example {'email', 'phone'}.
  Set<String> get invalidFields {
    final errors = details['errors'];
    if (errors is! List) return const {};
    return {
      for (final e in errors)
        if (e is Map && e['loc'] is List && (e['loc'] as List).isNotEmpty)
          '${(e['loc'] as List).last}',
    };
  }

  @override
  String toString() => 'ApiError($code, $statusCode)';
}

/// Runs an API call and turns a [DioException] into an [ApiError].
Future<T> callApi<T>(Future<T> Function() call) async {
  try {
    return await call();
  } on DioException catch (e) {
    throw ApiError.fromDio(e);
  }
}
