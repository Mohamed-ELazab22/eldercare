import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_client.dart';
import '../../core/api/api_error.dart';
import '../auth/auth_controller.dart';
import 'instructions_models.dart';

/// Instructions (FR-057, FR-062, FR-050). Every rule is checked by the
/// backend; the app only hides buttons that would be refused.
class InstructionsRepository {
  InstructionsRepository(this._dio);

  final Dio _dio;

  static List<Instruction> _list(Map<String, dynamic> json) => [
    for (final item in json['items'] as List)
      Instruction.fromJson(item as Map<String, dynamic>),
  ];

  Future<List<Instruction>> forPatient(String patientId) => callApi(() async {
    final r = await _dio.get<Map<String, dynamic>>(
      '/patients/$patientId/instructions',
    );
    return _list(r.data!);
  });

  Future<List<Instruction>> forReferral(String referralId) => callApi(() async {
    final r = await _dio.get<Map<String, dynamic>>(
      '/referrals/$referralId/instructions',
    );
    return _list(r.data!);
  });

  /// A plain-text instruction, delivered at once (FR-057).
  Future<Instruction> create(
    String patientId, {
    required InstructionRecipient recipient,
    String? referralId,
    required InstructionContent content,
  }) => callApi(() async {
    final r = await _dio.post<Map<String, dynamic>>(
      '/patients/$patientId/instructions',
      data: {
        'recipient': recipient.name,
        'referral_id': ?referralId,
        'content': content.toJson(),
      },
    );
    return Instruction.fromJson(r.data!);
  });

  /// A new version of a delivered instruction; it replaces the old one for
  /// the recipient (FR-062).
  Future<Instruction> revise(String id, InstructionContent content) =>
      callApi(() async {
        final r = await _dio.post<Map<String, dynamic>>(
          '/instructions/$id/versions',
          data: {'content': content.toJson()},
        );
        return Instruction.fromJson(r.data!);
      });
}

final instructionsRepositoryProvider = Provider<InstructionsRepository>(
  (ref) => InstructionsRepository(ref.watch(dioProvider)),
);

void _signedIn(Ref ref) {
  if (ref.watch(authControllerProvider) is! SignedIn) {
    throw const ApiError('not_authenticated');
  }
}

final patientInstructionsProvider = FutureProvider.autoDispose
    .family<List<Instruction>, String>((ref, patientId) {
      _signedIn(ref);
      return ref.watch(instructionsRepositoryProvider).forPatient(patientId);
    }, retry: (_, _) => null);

final referralInstructionsProvider = FutureProvider.autoDispose
    .family<List<Instruction>, String>((ref, referralId) {
      _signedIn(ref);
      return ref.watch(instructionsRepositoryProvider).forReferral(referralId);
    }, retry: (_, _) => null);
