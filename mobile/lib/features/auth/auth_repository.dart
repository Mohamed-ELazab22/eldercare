import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_client.dart';
import '../../core/api/api_error.dart';
import '../../core/auth/auth_interceptor.dart';
import '../../core/auth/session.dart';

/// Calls the /auth and /account endpoints. Every failure is an [ApiError].
class AuthRepository {
  AuthRepository(this._dio);

  final Dio _dio;

  static final _noToken = Options(extra: {skipAuth: true});

  Future<Session> login({required String email, required String password}) =>
      _session('/auth/login', {
        'email': email,
        'password': password,
      }, options: _noToken);

  Future<Session> register({
    required String email,
    required String password,
    required String fullName,
    required UserRole role,
  }) => _session('/auth/register', {
    'email': email,
    'password': password,
    'full_name': fullName,
    'role': role.apiName,
  }, options: _noToken);

  /// Revokes the refresh token on the server. Errors are ignored: the app
  /// has already forgotten the tokens, and the refresh token expires anyway.
  Future<void> logout(String refreshToken) async {
    try {
      await _dio.post<void>(
        '/auth/logout',
        data: {'refresh_token': refreshToken},
        options: _noToken,
      );
    } on DioException {
      // ignore
    }
  }

  /// Returns new tokens: the server ends every other session (FR-003).
  Future<Session> changePassword({
    required String currentPassword,
    required String newPassword,
  }) => _session('/auth/change-password', {
    'current_password': currentPassword,
    'new_password': newPassword,
  });

  Future<void> deactivate({required String password}) => callApi(
    () => _dio.post<void>('/account/deactivate', data: {'password': password}),
  );

  Future<Session> _session(
    String path,
    Map<String, dynamic> body, {
    Options? options,
  }) => callApi(() async {
    final response = await _dio.post<Map<String, dynamic>>(
      path,
      data: body,
      options: options,
    );
    return Session.fromJson(response.data!);
  });
}

final authRepositoryProvider = Provider<AuthRepository>(
  (ref) => AuthRepository(ref.watch(dioProvider)),
);
