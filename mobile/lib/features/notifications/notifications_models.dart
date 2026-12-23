/// One in-app notification (FR-069). The server stores no text: the app
/// writes the sentence from [type] and [actorName] in the reader's language,
/// so a notification never shows a medical detail.
class AppNotification {
  const AppNotification({
    required this.id,
    required this.type,
    required this.actorName,
    required this.referenceType,
    required this.referenceId,
    required this.isRead,
    required this.createdAt,
  });

  factory AppNotification.fromJson(Map<String, dynamic> json) =>
      AppNotification(
        id: json['id'] as String,
        type: json['type'] as String,
        actorName: json['actor_name'] as String?,
        referenceType: json['reference_type'] as String,
        referenceId: json['reference_id'] as String,
        isRead: json['is_read'] as bool,
        createdAt: DateTime.parse(json['created_at'] as String).toLocal(),
      );

  final String id;
  final String type;
  final String? actorName;

  /// relationship, referral or instruction: what tapping it opens.
  final String referenceType;
  final String referenceId;
  final bool isRead;
  final DateTime createdAt;

  AppNotification copyWith({bool? isRead}) => AppNotification(
    id: id,
    type: type,
    actorName: actorName,
    referenceType: referenceType,
    referenceId: referenceId,
    isRead: isRead ?? this.isRead,
    createdAt: createdAt,
  );
}

class NotificationPage {
  const NotificationPage({required this.items, required this.unreadCount});

  factory NotificationPage.fromJson(Map<String, dynamic> json) =>
      NotificationPage(
        items: [
          for (final item in json['items'] as List)
            AppNotification.fromJson(item as Map<String, dynamic>),
        ],
        unreadCount: json['unread_count'] as int,
      );

  final List<AppNotification> items;
  final int unreadCount;
}
