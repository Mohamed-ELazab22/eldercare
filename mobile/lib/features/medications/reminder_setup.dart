import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_timezone/flutter_timezone.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/theme/app_colors.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/time/clock.dart';
import '../../core/time/time_zones.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import 'medication_widgets.dart';
import 'reminder_sync.dart';
import 'schedule_editor.dart' show profileTimezoneProvider;

/// The phone's own time-zone name (for example "Africa/Cairo"). Tests
/// replace it.
final deviceTimezoneProvider = FutureProvider<String>((ref) async {
  final info = await FlutterTimezone.getLocalTimezone();
  return info.identifier;
});

/// Whether two zone names give the same time right now. Offsets are
/// compared, not names, so two zones with the same time show no notice.
/// A name the database does not know (some phones report an alias such as
/// "Egypt") counts as the same: the app cannot tell, so it does not warn.
bool sameTimeNow(String a, String b, DateTime now) {
  if (a == b || !isKnownZone(a) || !isKnownZone(b)) return true;
  return inZone(now, a).timeZoneOffset == inZone(now, b).timeZoneOffset;
}

/// The notices on the patient's Home, each shown only when it applies
/// (plan step 6):
/// - the phone's time zone differs from the profile zone (decision 4);
/// - reminders exist but notifications are not allowed (Android 13+);
/// - exact alarms are not allowed, so reminders may be late (Android 12+).
class ReminderNotices extends ConsumerWidget {
  const ReminderNotices({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final sync = ref.watch(reminderSyncProvider);
    final profileZone = ref.watch(profileTimezoneProvider);
    final phoneZone = ref.watch(deviceTimezoneProvider).value;
    final now = ref.watch(clockProvider)();
    final notifier = ref.read(reminderSyncProvider.notifier);

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (profileZone != null &&
            phoneZone != null &&
            !sameTimeNow(profileZone, phoneZone, now))
          _Notice(
            key: const Key('timezone-notice'),
            icon: Icons.public,
            text: l10n.timezoneNotice(phoneZone, profileZone),
          ),
        if (sync.hasReminders && sync.notificationsAllowed == false)
          _Notice(
            key: const Key('notification-permission'),
            icon: Icons.notifications_off_outlined,
            text: l10n.notificationPermissionText,
            action: FilledButton.icon(
              key: const Key('allow-notifications'),
              onPressed: notifier.requestNotifications,
              icon: const Icon(Icons.notifications_active_outlined),
              label: Text(l10n.allowNotifications),
            ),
          ),
        if (sync.hasReminders && sync.exactAllowed == false)
          _Notice(
            key: const Key('exact-alarm-notice'),
            icon: Icons.alarm_off,
            text: l10n.exactAlarmNotice,
            action: OutlinedButton.icon(
              key: const Key('open-exact-alarm'),
              onPressed: () => Navigator.of(context).push(
                MaterialPageRoute<void>(
                  builder: (_) => const ExactAlarmScreen(),
                ),
              ),
              icon: const Icon(Icons.alarm_on),
              label: Text(l10n.exactAlarmTitle),
            ),
          ),
      ],
    );
  }
}

class _Notice extends StatelessWidget {
  const _Notice({
    super.key,
    required this.icon,
    required this.text,
    this.action,
  });

  final IconData icon;
  final String text;
  final Widget? action;

  @override
  Widget build(BuildContext context) {
    return Card(
      color: AppColors.warningBg,
      margin: const EdgeInsets.only(bottom: AppSpace.cardGap),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            IconLine(icon: icon, color: AppColors.warning, text: text),
            if (action != null) ...[
              const SizedBox(height: 8),
              Align(
                alignment: AlignmentDirectional.centerStart,
                child: SizedBox(height: 48, child: action),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

/// Explains the exact-alarm permission before opening the system setting.
class ExactAlarmScreen extends ConsumerWidget {
  const ExactAlarmScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final allowed = ref.watch(reminderSyncProvider).exactAllowed;
    return Scaffold(
      appBar: AppBar(title: AppBarTitle(l10n.exactAlarmTitle)),
      body: SafeArea(
        child: ListView(
          padding: AppSpace.screen,
          children: [
            const Icon(Icons.alarm, size: 64, color: AppColors.primary),
            const SizedBox(height: 16),
            Text(
              l10n.exactAlarmExplanation,
              style: Theme.of(context).textTheme.bodyLarge,
            ),
            const SizedBox(height: 24),
            if (allowed == true)
              IconLine(
                icon: Icons.check_circle,
                color: AppColors.ok,
                bold: true,
                text: l10n.saved,
              )
            else
              ConstrainedBox(
                constraints: const BoxConstraints(minHeight: 56),
                child: FilledButton.icon(
                  key: const Key('open-exact-alarm-settings'),
                  onPressed: () => ref
                      .read(reminderSyncProvider.notifier)
                      .requestExactAlarms(),
                  icon: const Icon(Icons.settings),
                  label: Text(
                    l10n.openSettings,
                    style: const TextStyle(fontSize: 18),
                  ),
                ),
              ),
            const SizedBox(height: 16),
            const ReminderHelpLink(),
          ],
        ),
      ),
    );
  }
}

/// A button that opens [ReminderHelpScreen].
class ReminderHelpLink extends StatelessWidget {
  const ReminderHelpLink({super.key});

  @override
  Widget build(BuildContext context) {
    return Align(
      alignment: AlignmentDirectional.centerStart,
      child: TextButton.icon(
        key: const Key('open-reminder-help'),
        style: TextButton.styleFrom(minimumSize: const Size(48, 48)),
        onPressed: () => Navigator.of(context).push(
          MaterialPageRoute<void>(builder: (_) => const ReminderHelpScreen()),
        ),
        icon: const Icon(Icons.help_outline),
        label: Text(AppLocalizations.of(context).reminderHelpTitle),
      ),
    );
  }
}

/// What the patient can do so reminders arrive, especially on phones with
/// strong battery savers (Xiaomi, Redmi and similar), and the limits of the
/// 72-hour window.
class ReminderHelpScreen extends StatelessWidget {
  const ReminderHelpScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final body = Theme.of(context).textTheme.bodyLarge;
    return Scaffold(
      appBar: AppBar(title: AppBarTitle(l10n.reminderHelpTitle)),
      body: SafeArea(
        child: ListView(
          padding: AppSpace.screen,
          children: [
            Text(l10n.reminderHelpBattery, style: body),
            const SizedBox(height: 8),
            IconLine(
              icon: Icons.play_circle_outline,
              text: l10n.reminderHelpAutostart,
            ),
            IconLine(
              icon: Icons.battery_charging_full,
              text: l10n.reminderHelpBatterySaver,
            ),
            IconLine(
              icon: Icons.notifications_active_outlined,
              text: l10n.reminderHelpNotifications,
            ),
            const SizedBox(height: 24),
            IconLine(icon: Icons.event_repeat, text: l10n.reminderHelpWindow),
            const SizedBox(height: 16),
            IconLine(icon: Icons.lock_outline, text: l10n.reminderHelpPrivacy),
          ],
        ),
      ),
    );
  }
}
