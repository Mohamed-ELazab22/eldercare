import 'dart:async';

import 'package:flutter/foundation.dart'
    show defaultTargetPlatform, TargetPlatform;
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:timezone/timezone.dart' as tz;

import '../../core/time/time_zones.dart';

/// The text of every reminder notification. It never names a medication or
/// an exercise, on the lock screen or after unlocking (M4 decision 3, plan
/// point B; M12). [channelId] is the Android channel: medication and exercise
/// reminders have one each, so the patient can turn either off on its own.
typedef ReminderText = ({
  String channelId,
  String title,
  String body,
  String channelName,
  String channelDescription,
});

/// The phone's local notifications, as the reminder code needs them.
///
/// [PluginLocalReminders] is the real one. Tests use a fake, so no test
/// touches the phone's notification system.
abstract class LocalReminders {
  /// Shows a notification at [at] (an instant). [exact] uses an exact alarm
  /// (needs the exact-alarm permission); otherwise Android may deliver it
  /// a few minutes late. [payload] is the dose's occurrence key; it is never
  /// shown, and comes back through [taps] when the notification is tapped.
  Future<void> schedule(
    int id,
    DateTime at,
    ReminderText text, {
    required bool exact,
    String? payload,
  });

  Future<void> cancel(int id);

  Future<void> cancelAll();

  /// Ids of the notifications still waiting to be shown.
  Future<Set<int>> pendingIds();

  /// Whether exact alarms are allowed (Android 12+ asks the user).
  Future<bool> canScheduleExact();

  /// Whether notifications are allowed (Android 13+ asks the user).
  Future<bool> notificationsEnabled();

  /// Asks for the notification permission; true if granted.
  Future<bool> requestNotificationPermission();

  /// Opens the system setting for exact alarms; true if allowed afterwards.
  Future<bool> requestExactAlarmPermission();

  /// The payload of each notification the patient taps while the app is
  /// running (null for a notification without one), so Home can reload
  /// today's doses and show the tapped dose.
  Stream<String?> get taps;

  /// The payload of the notification that started the app, if it was started
  /// by tapping one. Answers only the first time it is asked, so the same tap
  /// is not used again after logging out and in.
  Future<String?> launchPayload();
}

/// Local notifications through `flutter_local_notifications`.
class PluginLocalReminders implements LocalReminders {
  final _plugin = FlutterLocalNotificationsPlugin();
  final _taps = StreamController<String?>.broadcast();
  Future<void>? _ready;
  var _launchAsked = false;

  AndroidFlutterLocalNotificationsPlugin? get _android => _plugin
      .resolvePlatformSpecificImplementation<
        AndroidFlutterLocalNotificationsPlugin
      >();

  /// Tapping a notification opens the app on Home and tells [taps], so the
  /// list of doses is reloaded. No answer is given from the notification
  /// (point C).
  Future<void> _init() => _ready ??= () async {
    ensureTimeZones();
    await _plugin.initialize(
      settings: const InitializationSettings(
        android: AndroidInitializationSettings('@mipmap/ic_launcher'),
      ),
      onDidReceiveNotificationResponse: (response) =>
          _taps.add(response.payload),
    );
  }();

  @override
  Stream<String?> get taps => _taps.stream;

  @override
  Future<String?> launchPayload() async {
    if (_launchAsked || !_isAndroid) return null;
    _launchAsked = true;
    await _init();
    final details = await _plugin.getNotificationAppLaunchDetails();
    if (details == null || !details.didNotificationLaunchApp) return null;
    return details.notificationResponse?.payload;
  }

  bool get _isAndroid => defaultTargetPlatform == TargetPlatform.android;

  @override
  Future<void> schedule(
    int id,
    DateTime at,
    ReminderText text, {
    required bool exact,
    String? payload,
  }) async {
    await _init();
    await _plugin.zonedSchedule(
      id: id,
      // An instant: the server already worked out the time in the
      // patient's profile zone.
      scheduledDate: tz.TZDateTime.from(at.toUtc(), tz.UTC),
      title: text.title,
      body: text.body,
      notificationDetails: NotificationDetails(
        android: AndroidNotificationDetails(
          text.channelId,
          text.channelName,
          channelDescription: text.channelDescription,
          importance: Importance.high,
          priority: Priority.high,
          category: AndroidNotificationCategory.reminder,
          visibility: NotificationVisibility.private,
        ),
      ),
      androidScheduleMode: exact
          ? AndroidScheduleMode.exactAllowWhileIdle
          : AndroidScheduleMode.inexactAllowWhileIdle,
      payload: payload,
    );
  }

  @override
  Future<void> cancel(int id) async {
    await _init();
    await _plugin.cancel(id: id);
  }

  @override
  Future<void> cancelAll() async {
    await _init();
    await _plugin.cancelAll();
  }

  @override
  Future<Set<int>> pendingIds() async {
    await _init();
    final pending = await _plugin.pendingNotificationRequests();
    return {for (final p in pending) p.id};
  }

  @override
  Future<bool> canScheduleExact() async {
    if (!_isAndroid) return true;
    await _init();
    return await _android?.canScheduleExactNotifications() ?? false;
  }

  @override
  Future<bool> notificationsEnabled() async {
    if (!_isAndroid) return true;
    await _init();
    return await _android?.areNotificationsEnabled() ?? false;
  }

  @override
  Future<bool> requestNotificationPermission() async {
    if (!_isAndroid) return true;
    await _init();
    return await _android?.requestNotificationsPermission() ?? false;
  }

  @override
  Future<bool> requestExactAlarmPermission() async {
    if (!_isAndroid) return true;
    await _init();
    return await _android?.requestExactAlarmsPermission() ?? false;
  }
}

/// The Android channel of dose reminders (M4).
const medicationChannelId = 'medication_reminders';

/// The Android channel of exercise reminders (M12).
const exerciseChannelId = 'exercise_reminders';

final localRemindersProvider = Provider<LocalReminders>(
  (ref) => PluginLocalReminders(),
);
