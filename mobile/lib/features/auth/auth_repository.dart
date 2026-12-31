import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart' show DateFormat;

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

  /// The version of the consent text the sign-up shows (M16, ADR-041). The
  /// server refuses any other, so a new text needs a new app release.
  static const consentVersion = '2026-12-31';

  /// [gender] and [dateOfBirth] are for a patient only; the server refuses
  /// them for other roles. [syndicateNumber] is for a doctor or
  /// physiotherapist only, and required for them (ADR-042).
  Future<Session> register({
    required String email,
    required String password,
    required String fullName,
    required UserRole role,
    String? gender,
    DateTime? dateOfBirth,
    String? syndicateNumber,
  }) => _session('/auth/register', {
    'email': email,
    'password': password,
    'full_name': fullName,
    'role': role.apiName,
    // Sent only after the person ticked the box (the screen checks it).
    'health_data_consent': true,
    'consent_version': consentVersion,
    'gender': ?gender,
    if (dateOfBirth != null)
      'date_of_birth': DateFormat('yyyy-MM-dd').format(dateOfBirth),
    'syndicate_number': ?syndicateNumber,
  }, options: _noToken);

  /// An account made before M16 agrees to the consent text (once).
  Future<AppUser> acceptConsent() => callApi(() async {
    final response = await _dio.post<Map<String, dynamic>>(
      '/auth/consent',
      data: {'health_data_consent': true, 'consent_version': consentVersion},
    );
    return AppUser.fromJson(response.data!);
  });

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
