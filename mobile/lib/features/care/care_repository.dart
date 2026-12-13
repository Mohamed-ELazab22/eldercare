import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_client.dart';
import '../../core/api/api_error.dart';
import '../auth/auth_controller.dart';
import 'care_models.dart';

/// Invitations and care relationships (FR-011–FR-016).
///
/// Every rule is checked by the backend; the app only shows the result. For
/// example, a doctor's app never sends scopes, but if it did the server would
/// refuse them.
class CareRepository {
  CareRepository(this._dio);

  final Dio _dio;

  /// [scopes] only for a patient's invitation (the doctor gets them on
  /// acceptance); a doctor passes null.
  Future<Invitation> createInvitation({List<Scope>? scopes}) =>
      callApi(() async {
        final response = await _dio.post<Map<String, dynamic>>(
          '/invitations',
          data: {if (scopes != null) 'proposed_scopes': Scope.toApi(scopes)},
        );
        return Invitation.fromJson(response.data!);
      });

  Future<List<Invitation>> myInvitations() => callApi(() async {
    final response = await _dio.get<Map<String, dynamic>>('/invitations');
    return [
      for (final item in response.data!['items'] as List)
        Invitation.fromJson(item as Map<String, dynamic>),
    ];
  });

  Future<void> cancelInvitation(String id) =>
      callApi(() => _dio.post<void>('/invitations/$id/cancel'));

  // The code always goes in the request body, never in the URL.

  Future<InvitationPreview> preview(String code) => callApi(() async {
    final response = await _dio.post<Map<String, dynamic>>(
      '/invitations/preview',
      data: {'code': code},
    );
    return InvitationPreview.fromJson(response.data!);
  });

  /// [scopes]: a patient accepting a doctor's code chooses them (an empty list
  /// is allowed); a doctor passes null and gets what the patient attached.
  Future<CareRelationship> accept(String code, {List<Scope>? scopes}) =>
      callApi(() async {
        final response = await _dio.post<Map<String, dynamic>>(
          '/invitations/accept',
          data: {
            'code': code,
            if (scopes != null) 'scopes': Scope.toApi(scopes),
          },
        );
        return CareRelationship.fromJson(response.data!);
      });

  Future<void> reject(String code) => callApi(
    () => _dio.post<void>('/invitations/reject', data: {'code': code}),
  );

  Future<List<CareRelationship>> relationships() => callApi(() async {
    final response = await _dio.get<Map<String, dynamic>>('/relationships');
    return [
      for (final item in response.data!['items'] as List)
        CareRelationship.fromJson(item as Map<String, dynamic>),
    ];
  });

  /// Patient only: the full set of scopes this doctor has from now on.
  Future<CareRelationship> setScopes(
    String relationshipId,
    List<Scope> scopes,
  ) => callApi(() async {
    final response = await _dio.put<Map<String, dynamic>>(
      '/relationships/$relationshipId/consents',
      data: {'scopes': Scope.toApi(scopes)},
    );
    return CareRelationship.fromJson(response.data!);
  });

  Future<void> terminate(String relationshipId) => callApi(
    () => _dio.post<void>('/relationships/$relationshipId/terminate'),
  );
}

final careRepositoryProvider = Provider<CareRepository>(
  (ref) => CareRepository(ref.watch(dioProvider)),
);

/// The signed-in user's active relationships: a patient's care team or a
/// doctor's patients. autoDispose so the next user never sees them; screens
/// call `ref.invalidate(myRelationshipsProvider)` after a change.
final myRelationshipsProvider =
    FutureProvider.autoDispose<List<CareRelationship>>((ref) {
      final auth = ref.watch(authControllerProvider);
      if (auth is! SignedIn) throw const ApiError('not_authenticated');
      return ref.watch(careRepositoryProvider).relationships();
    }, retry: (_, _) => null);

/// Invitations the signed-in user created, newest first.
final myInvitationsProvider = FutureProvider.autoDispose<List<Invitation>>((
  ref,
) {
  final auth = ref.watch(authControllerProvider);
  if (auth is! SignedIn) throw const ApiError('not_authenticated');
  return ref.watch(careRepositoryProvider).myInvitations();
}, retry: (_, _) => null);
