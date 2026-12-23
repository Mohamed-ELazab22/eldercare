import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_client.dart';
import '../../core/api/api_error.dart';
import '../auth/auth_controller.dart';
import 'notifications_models.dart';

/// In-app notifications (FR-069, FR-070). Each user sees only their own; the
/// backend checks it.
class NotificationsRepository {
  NotificationsRepository(this._dio);

  final Dio _dio;

  Future<NotificationPage> list() => callApi(() async {
    final r = await _dio.get<Map<String, dynamic>>('/notifications');
    return NotificationPage.fromJson(r.data!);
  });

  Future<int> unreadCount() => callApi(() async {
    final r = await _dio.get<Map<String, dynamic>>(
      '/notifications/unread-count',
    );
    return r.data!['unread_count'] as int;
  });

  Future<void> setRead(String id, {required bool read}) => callApi(() async {
    await _dio.post<Map<String, dynamic>>(
      '/notifications/$id/${read ? 'read' : 'unread'}',
    );
  });

  Future<void> readAll() => callApi(() async {
    await _dio.post<Map<String, dynamic>>('/notifications/read-all');
  });
}

final notificationsRepositoryProvider = Provider<NotificationsRepository>(
  (ref) => NotificationsRepository(ref.watch(dioProvider)),
);

void _signedIn(Ref ref) {
  if (ref.watch(authControllerProvider) is! SignedIn) {
    throw const ApiError('not_authenticated');
  }
}

/// The number on the bell. Refreshed by [NotificationBell] while the app is
/// open (polling, FR-070).
final unreadCountProvider = FutureProvider.autoDispose<int>((ref) {
  _signedIn(ref);
  return ref.watch(notificationsRepositoryProvider).unreadCount();
}, retry: (_, _) => null);

final notificationsProvider = FutureProvider.autoDispose<NotificationPage>((
  ref,
) {
  _signedIn(ref);
  return ref.watch(notificationsRepositoryProvider).list();
}, retry: (_, _) => null);
