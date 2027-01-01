import 'dart:async';
import 'dart:ui' show PlatformDispatcher;

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart' show AppLifecycleListener, Locale;

import '../../core/auth/session.dart';
import '../../core/l10n/locale_provider.dart';
import '../../core/time/clock.dart';
import '../../l10n/app_localizations.dart';
import '../auth/auth_controller.dart';
import '../rehab/rehab_repository.dart';
import 'local_reminders.dart';
import 'medications_models.dart';
import 'device_settings.dart';
import 'medications_repository.dart';
import 'reminder_planner.dart';

/// What the last refresh found out about the phone's permissions.
class ReminderSyncState {
  const ReminderSyncState({
    this.exactAllowed,
    this.notificationsAllowed,
    this.reminderCount = 0,
    this.lastSync,
  });

  /// Whether exact alarms are allowed; null before the first refresh. When
  /// false, reminders are inexact and may come a few minutes late.
  final bool? exactAllowed;

  /// Whether the phone lets ElderCare show notifications (Android 13+ asks).
  final bool? notificationsAllowed;

  /// How many dose and exercise reminders the phone holds now.
  final int reminderCount;
  final DateTime? lastSync;

  bool get hasReminders => reminderCount > 0;
}

/// Keeps the phone's reminder notifications in step with the server
/// (plan step 5).
///
/// - Refreshes the 72-hour window when a patient signs in or the app starts
///   with a saved session, when the app comes back to the foreground, after
///   a reminder is saved or deleted, and after an answer. Notifications that
///   are no longer in the window are cancelled.
/// - Cancels every notification on logout, deactivation and session expiry
///   (all of them end in SignedOut).
/// - Reminders survive a phone restart through the plugin's boot receiver
///   (AndroidManifest.xml).
class ReminderSync extends Notifier<ReminderSyncState> {
  LocalReminders get _local => ref.read(localRemindersProvider);
  bool _running = false;
  bool _again = false;

  @override
  ReminderSyncState build() {
    ref.listen(authControllerProvider, (previous, next) {
      if (next is SignedOut && previous is! SignedOut) {
        unawaited(_local.cancelAll());
      } else if (next is SignedIn) {
        unawaited(checkPermissions());
        unawaited(sync());
      }
    }, fireImmediately: true);
    final lifecycle = AppLifecycleListener(
      onResume: () {
        unawaited(checkPermissions());
        unawaited(sync());
      },
    );
    ref.onDispose(lifecycle.dispose);
    return const ReminderSyncState();
  }

  bool get _isPatient {
    final auth = ref.read(authControllerProvider);
    return auth is SignedIn && auth.user.role == UserRole.patient;
  }

  /// The app's texts in its language (or the phone's, if none was chosen).
  AppLocalizations _l10n() {
    final chosen = ref.read(localeProvider);
    final phone = PlatformDispatcher.instance.locale.languageCode;
    final code = chosen?.languageCode ?? (phone == 'ar' ? 'ar' : 'en');
    return lookupAppLocalizations(Locale(code));
  }

  /// The generic text of a dose reminder.
  ReminderText _text() {
    final l10n = _l10n();
    return (
      channelId: medicationChannelId,
      title: l10n.notificationTitle,
      body: l10n.notificationBody,
      channelName: l10n.notificationChannelName,
      channelDescription: l10n.notificationChannelDescription,
    );
  }

  /// The generic text of an exercise reminder: no exercise or condition is
  /// named (M12).
  ReminderText _exerciseText() {
    final l10n = _l10n();
    return (
      channelId: exerciseChannelId,
      title: l10n.exerciseNotificationTitle,
      body: l10n.notificationBody,
      channelName: l10n.exerciseNotificationChannelName,
      channelDescription: l10n.exerciseNotificationChannelDescription,
    );
  }

  /// Refreshes the window. Safe to call often: calls that arrive while one
  /// is running are merged into one more run. Errors (for example no
  /// network) leave the current reminders in place; the next refresh tries
  /// again.
  Future<void> sync() async {
    if (!_isPatient) return;
    if (_running) {
      _again = true;
      return;
    }
    _running = true;
    try {
      do {
        _again = false;
        await _syncOnce();
      } while (_again && ref.mounted && _isPatient);
    } catch (_) {
      // Keep the reminders the phone already has.
    } finally {
      _running = false;
    }
  }

  Future<void> _syncOnce() async {
    final now = ref.read(clockProvider)().toUtc();
    final end = now.add(reminderWindow);
    // Doses and exercises are planned in one pass (one window, one limit),
    // so a refresh never cancels the other kind. If either list cannot be
    // loaded, nothing changes (the error ends this run).
    final (list, exercises) = await (
      ref.read(medicationsRepositoryProvider).occurrences(now, end),
      ref.read(rehabRepositoryProvider).myExerciseOccurrences(now, end),
    ).wait;
    if (!ref.mounted || !_isPatient) return;
    final planned = planReminders(list.items, now, exercises: exercises);
    final wanted = {for (final p in planned) p.id};
    final exact = await _local.canScheduleExact();
    final notifications = await _local.notificationsEnabled();
    final doseText = _text();
    final exerciseText = _exerciseText();

    for (final id in await _local.pendingIds()) {
      // "Remind me later" notifications stay until they are shown.
      if (!isRemindLaterId(id) && !wanted.contains(id)) {
        await _local.cancel(id);
      }
    }
    for (final reminder in planned) {
      // Scheduling an id again replaces it, so a moved time is updated.
      // The occurrence key travels with the notification, so a tap can show
      // which dose it was for, or open the exercises (the text itself stays
      // generic).
      await _local.schedule(
        reminder.id,
        reminder.at,
        reminder.exercise ? exerciseText : doseText,
        exact: exact,
        payload: reminder.key,
      );
    }
    if (ref.mounted) {
      state = ReminderSyncState(
        exactAllowed: exact,
        notificationsAllowed: notifications,
        reminderCount: planned.length,
        lastSync: now,
      );
    }
  }

  /// Reads the two permissions from the phone, without the server, so the
  /// notices on Home and the first-launch question (phone test,
  /// 2027-01-01) show even before any reminder exists or when the server
  /// cannot be reached.
  Future<void> checkPermissions() async {
    if (!_isPatient) return;
    try {
      final exact = await _local.canScheduleExact();
      final notifications = await _local.notificationsEnabled();
      if (!ref.mounted) return;
      state = ReminderSyncState(
        exactAllowed: exact,
        notificationsAllowed: notifications,
        reminderCount: state.reminderCount,
        lastSync: state.lastSync,
      );
    } catch (_) {
      // Unknown: no notice this time.
    }
  }

  /// Asks for the notification permission (Android 13+), then refreshes.
  Future<void> requestNotifications() async {
    await _local.requestNotificationPermission();
    await checkPermissions();
    await sync();
  }

  /// Opens the app's notification settings (the notice on Home). Android
  /// shows its permission question only once or twice; after that only the
  /// settings can turn notifications on. Refreshed when the app comes back.
  Future<void> openNotificationSettings() async {
    await ref.read(deviceSettingsProvider).openNotificationSettings();
    await checkPermissions();
  }

  /// Opens the exact-alarm setting (Android 12+), then refreshes. The user
  /// may refuse; reminders then stay inexact.
  Future<void> requestExactAlarms() async {
    await _local.requestExactAlarmPermission();
    await checkPermissions();
    await sync();
  }

  /// "Remind me later": one more notification in 15 minutes. Nothing is
  /// sent to the server; the dose stays unanswered. Returns the time.
  Future<DateTime> remindLater(Occurrence occurrence) async {
    final at = ref.read(clockProvider)().toUtc().add(remindLaterDelay);
    final exact = await _local.canScheduleExact();
    await _local.schedule(
      remindLaterId(occurrence.key),
      at,
      _text(),
      exact: exact,
      payload: occurrence.key,
    );
    return at;
  }
}

final reminderSyncProvider = NotifierProvider<ReminderSync, ReminderSyncState>(
  ReminderSync.new,
);
