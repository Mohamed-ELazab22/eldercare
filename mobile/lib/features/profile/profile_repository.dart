import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_client.dart';
import '../../core/api/api_error.dart';
import '../auth/auth_controller.dart';
import 'profile_models.dart';

class ProfileRepository {
  ProfileRepository(this._dio);

  final Dio _dio;

  Future<Profile> getMine() => callApi(() async {
    final response = await _dio.get<Map<String, dynamic>>('/profiles/me');
    return Profile.fromJson(response.data!);
  });

  /// PATCH: only the keys in [changes] are updated; a null value clears an
  /// optional field (for example `'emergency_contact': null`).
  Future<PatientProfile> updatePatient(Map<String, dynamic> changes) =>
      callApi(() async {
        final response = await _dio.patch<Map<String, dynamic>>(
          '/profiles/me/patient',
          data: changes,
        );
        return PatientProfile.fromJson(response.data!);
      });

  Future<ProviderProfile> updateProvider(Map<String, dynamic> changes) =>
      callApi(() async {
        final response = await _dio.patch<Map<String, dynamic>>(
          '/profiles/me/provider',
          data: changes,
        );
        return ProviderProfile.fromJson(response.data!);
      });
}

final profileRepositoryProvider = Provider<ProfileRepository>(
  (ref) => ProfileRepository(ref.watch(dioProvider)),
);

/// The signed-in user's profile; screens call `ref.invalidate(myProfileProvider)`
/// after saving.
///
/// autoDispose: after logout no screen uses it, so it is thrown away; the next
/// user never sees the previous user's profile, not even while loading.
/// No automatic retry: on failure the screen shows an error with a retry button.
final myProfileProvider = FutureProvider.autoDispose<Profile>((ref) {
  final auth = ref.watch(authControllerProvider);
  if (auth is! SignedIn) throw const ApiError('not_authenticated');
  return ref.watch(profileRepositoryProvider).getMine();
}, retry: (_, _) => null);
