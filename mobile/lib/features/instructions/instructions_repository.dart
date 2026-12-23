import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_client.dart';
import '../../core/api/api_error.dart';
import '../auth/auth_controller.dart';
import 'instructions_models.dart';

/// Instructions (FR-050, FR-057–FR-064). Every rule is checked by the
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

  // --- voice (FR-058–FR-064) ---------------------------------------------

  /// Uploads an M4A recording; the draft is made in the background. Returns
  /// the new (draft) instruction's id.
  Future<String> uploadVoice(
    String patientId, {
    required InstructionRecipient recipient,
    String? referralId,
    required List<int> audio,
    required int durationSeconds,
  }) => callApi(() async {
    final form = FormData.fromMap({
      'recipient': recipient.name,
      'referral_id': ?referralId,
      'duration_seconds': '$durationSeconds',
      'file': MultipartFile.fromBytes(
        audio,
        filename: 'instruction.m4a',
        contentType: DioMediaType('audio', 'mp4'),
      ),
    });
    final r = await _dio.post<Map<String, dynamic>>(
      '/patients/$patientId/instructions/voice',
      data: form,
    );
    return (r.data!['instruction'] as Map<String, dynamic>)['id'] as String;
  });

  Future<VoiceState> voiceState(String id) => callApi(() async {
    final r = await _dio.get<Map<String, dynamic>>('/instructions/$id/voice');
    return VoiceState.fromJson(r.data!);
  });

  Future<Instruction> get(String id) => callApi(() async {
    final r = await _dio.get<Map<String, dynamic>>('/instructions/$id');
    return Instruction.fromJson(r.data!);
  });

  Future<VoiceState> retryVoice(String id) => callApi(() async {
    final r = await _dio.post<Map<String, dynamic>>(
      '/instructions/$id/voice/retry',
    );
    return VoiceState.fromJson(r.data!);
  });

  /// Saves the corrected transcript and makes the draft again (FR-061).
  Future<VoiceState> restructure(String id, String transcript) =>
      callApi(() async {
        final r = await _dio.post<Map<String, dynamic>>(
          '/instructions/$id/voice/restructure',
          data: {'transcript': transcript},
        );
        return VoiceState.fromJson(r.data!);
      });

  Future<Instruction> saveDraft(String id, InstructionContent content) =>
      callApi(() async {
        final r = await _dio.put<Map<String, dynamic>>(
          '/instructions/$id/draft',
          data: {'content': content.toJson()},
        );
        return Instruction.fromJson(r.data!);
      });

  /// Approves the draft with its final text: delivered to the recipient.
  Future<Instruction> approve(String id, InstructionContent content) =>
      callApi(() async {
        final r = await _dio.post<Map<String, dynamic>>(
          '/instructions/$id/approve',
          data: {'content': content.toJson()},
        );
        return Instruction.fromJson(r.data!);
      });

  Future<Instruction> reject(String id) => callApi(() async {
    final r = await _dio.post<Map<String, dynamic>>('/instructions/$id/reject');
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
