import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_client.dart';
import '../../core/api/api_error.dart';
import 'safety_models.dart';

/// The medicine catalog and safety checks (FR-038–FR-045). The server applies
/// every rule: who may run a check, when a reason is needed, and whether a
/// check may still be used.
class SafetyRepository {
  SafetyRepository(this._dio);

  final Dio _dio;

  /// The server accepts 2 to 100 characters.
  static const minQueryLength = 2;
  static const maxQueryLength = 100;

  Future<T> _post<T>(
    String path,
    Map<String, dynamic> body,
    T Function(Map<String, dynamic>) fromJson,
  ) => callApi(() async {
    final response = await _dio.post<Map<String, dynamic>>(path, data: body);
    return fromJson(response.data!);
  });

  /// Up to 10 products, best first.
  Future<List<CatalogMatch>> search(String query) => callApi(() async {
    final response = await _dio.get<Map<String, dynamic>>(
      '/catalog/search',
      queryParameters: {'q': query},
    );
    return [
      for (final item in response.data!['items'] as List)
        CatalogMatch.fromJson(item as Map<String, dynamic>),
    ];
  });

  /// Doctors only. Only the typed name is sent, never patient data.
  Future<CatalogSuggestions> suggest(String query) =>
      _post('/catalog/suggest', {'query': query}, CatalogSuggestions.fromJson);

  /// Up to 10 ingredients from the list, best first (doctors only, ADR-036).
  Future<List<IngredientItem>> searchIngredients(String query) =>
      callApi(() async {
        final response = await _dio.get<Map<String, dynamic>>(
          '/catalog/ingredients',
          queryParameters: {'q': query},
        );
        return [
          for (final item in response.data!['items'] as List)
            IngredientItem.fromJson(item as Map<String, dynamic>),
        ];
      });

  /// Doctors only. Only the typed name is sent, never patient data.
  Future<IngredientSuggestions> suggestIngredients(String query) => _post(
    '/catalog/ingredient-suggestions',
    {'query': query},
    IngredientSuggestions.fromJson,
  );

  /// [linkMedicationId]: the check is for linking that free-text medication
  /// to the chosen product.
  Future<SafetyCheck> runCheck(
    String patientId,
    MedicineChoice medicine, {
    String? linkMedicationId,
  }) => _post('/patients/$patientId/safety-checks', {
    ...switch (medicine) {
      CatalogChoice(:final item) => {'catalog_product_id': item.id},
      FreeTextChoice(:final name) => {'entered_name': name},
      ConfirmedIngredientsChoice() => {
        'entered_name': medicine.name,
        'ingredient_ids': medicine.ingredientIds,
        'ingredients_origin': medicine.fromAi
            ? 'ai_suggestion'
            : 'doctor_selected',
      },
    },
    'medication_id': ?linkMedicationId,
  }, SafetyCheck.fromJson);

  /// Records the decision, which is final. If an earlier attempt reached the
  /// server but its answer was lost, the server says `safety_check_decided`;
  /// the check is then read back, so the doctor is not stuck.
  Future<SafetyCheck> decide(
    String patientId,
    String checkId,
    CheckDecision decision, {
    String? reason,
  }) async {
    final path = '/patients/$patientId/safety-checks/$checkId';
    try {
      return await _post('$path/decision', {
        'decision': decision.name,
        'reason': ?reason,
      }, SafetyCheck.fromJson);
    } on ApiError catch (e) {
      if (e.code != 'safety_check_decided') rethrow;
      final saved = await callApi(() async {
        final response = await _dio.get<Map<String, dynamic>>(path);
        return SafetyCheck.fromJson(response.data!);
      });
      if (saved.decision != decision) rethrow;
      return saved;
    }
  }
}

final safetyRepositoryProvider = Provider<SafetyRepository>(
  (ref) => SafetyRepository(ref.watch(dioProvider)),
);
