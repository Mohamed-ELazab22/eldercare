import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_client.dart';
import '../../core/api/api_error.dart';
import '../auth/auth_controller.dart';
import 'food_models.dart';

/// Food check-in (M11, ADR-037). The server decides everything: which day is
/// today, which chips get the calm line, and who may read the food log.
class FoodRepository {
  FoodRepository(this._dio);

  final Dio _dio;

  /// "Something else" text, at most 100 characters (as on the server).
  static const otherTextMax = 100;

  Future<List<FoodChip>> chips() => callApi(() async {
    final r = await _dio.get<Map<String, dynamic>>('/food/chips');
    return [
      for (final c in r.data!['chips'] as List)
        FoodChip.fromJson(c as Map<String, dynamic>),
    ];
  });

  Future<FoodToday> today() => callApi(() async {
    final r = await _dio.get<Map<String, dynamic>>('/me/food-checkin');
    return FoodToday.fromJson(r.data!);
  });

  Future<FoodSaved> save({
    required List<String> chipKeys,
    required bool noneOfThese,
    String? otherText,
  }) => callApi(() async {
    final r = await _dio.put<Map<String, dynamic>>(
      '/me/food-checkin',
      data: {
        'chip_keys': chipKeys,
        'none_of_these': noneOfThese,
        if (otherText != null && otherText.trim().isNotEmpty)
          'other_text': otherText.trim(),
      },
    );
    return FoodSaved.fromJson(r.data!);
  });

  Future<FoodSettings> settings() => callApi(() async {
    final r = await _dio.get<Map<String, dynamic>>('/me/food-settings');
    return FoodSettings.fromJson(r.data!);
  });

  Future<FoodSettings> saveAlcohol(String answer) => callApi(() async {
    final r = await _dio.put<Map<String, dynamic>>(
      '/me/food-settings',
      data: {'alcohol': answer},
    );
    return FoodSettings.fromJson(r.data!);
  });

  /// Doctors with the `medications` scope only.
  Future<FoodLog> log(String patientId) => callApi(() async {
    final r = await _dio.get<Map<String, dynamic>>(
      '/patients/$patientId/food-log',
    );
    return FoodLog.fromJson(r.data!);
  });
}

final foodRepositoryProvider = Provider<FoodRepository>(
  (ref) => FoodRepository(ref.watch(dioProvider)),
);

FoodRepository _signedIn(Ref ref) {
  if (ref.watch(authControllerProvider) is! SignedIn) {
    throw const ApiError('not_authenticated');
  }
  return ref.watch(foodRepositoryProvider);
}

final foodChipsProvider = FutureProvider.autoDispose<List<FoodChip>>(
  (ref) => _signedIn(ref).chips(),
  retry: (_, _) => null,
);

final foodTodayProvider = FutureProvider.autoDispose<FoodToday>(
  (ref) => _signedIn(ref).today(),
  retry: (_, _) => null,
);

final foodSettingsProvider = FutureProvider.autoDispose<FoodSettings>(
  (ref) => _signedIn(ref).settings(),
  retry: (_, _) => null,
);

final foodLogProvider = FutureProvider.autoDispose.family<FoodLog, String>(
  (ref, patientId) => _signedIn(ref).log(patientId),
  retry: (_, _) => null,
);
