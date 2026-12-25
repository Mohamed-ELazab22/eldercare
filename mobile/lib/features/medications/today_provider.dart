import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart' show AppLifecycleListener;

import '../../core/api/api_error.dart';
import '../../core/time/clock.dart';
import '../../core/time/time_zones.dart';
import '../auth/auth_controller.dart';
import 'medications_models.dart';
import 'local_reminders.dart';
import 'medications_repository.dart';

/// The patient's doses for the Home screen.
class TodayList {
  const TodayList({
    required this.items,
    required this.timezone,
    required this.today,
  });

  /// In time order: yesterday's doses that can still be answered, then
  /// today's doses.
  final List<Occurrence> items;

  /// The profile time zone the server used.
  final String timezone;

  /// Today's date in [timezone].
  final DateTime today;

  /// Whether [occurrence] falls on [today] in the profile zone (otherwise it
  /// is from yesterday).
  bool isToday(Occurrence occurrence) {
    final local = inZone(occurrence.scheduledAt, timezone);
    return local.year == today.year &&
        local.month == today.month &&
        local.day == today.day;
  }
}

/// Today's doses in the patient's profile time zone, plus yesterday's doses
/// that are still inside their answer window (24 hours after the dose).
///
/// Asks the server for a little more than a day on each side (the zone is
/// known only from the answer), then keeps the right local dates.
final todayOccurrencesProvider = FutureProvider.autoDispose<TodayList>((
  ref,
) async {
  if (ref.watch(authControllerProvider) is! SignedIn) {
    throw const ApiError('not_authenticated');
  }
  // Reload when the app comes back to the front (for example after tapping a
  // notification) and when a notification is tapped while the app is open.
  // Otherwise a dose added or changed since the list was loaded is missing.
  final lifecycle = AppLifecycleListener(onResume: ref.invalidateSelf);
  final taps = ref
      .watch(localRemindersProvider)
      .taps
      .listen((_) => ref.invalidateSelf());
  ref.onDispose(() {
    lifecycle.dispose();
    taps.cancel();
  });
  final now = ref.read(clockProvider)().toUtc();
  final list = await ref
      .watch(medicationsRepositoryProvider)
      .occurrences(
        now.subtract(const Duration(hours: 38)),
        now.add(const Duration(hours: 38)),
      );
  final local = inZone(now, list.timezone);
  final today = DateTime(local.year, local.month, local.day);
  final yesterday = DateTime(today.year, today.month, today.day - 1);
  bool onDate(Occurrence o, DateTime date) {
    final at = inZone(o.scheduledAt, list.timezone);
    return at.year == date.year && at.month == date.month && at.day == date.day;
  }

  return TodayList(
    items: [
      for (final o in list.items)
        if (onDate(o, today) ||
            (onDate(o, yesterday) &&
                o.status == OccurrenceStatus.due &&
                o.canAnswerAt(now)))
          o,
    ],
    timezone: list.timezone,
    today: today,
  );
}, retry: (_, _) => null);

/// A dose not answered this long after its time is shown as overdue: the
/// patient is asked to check with the doctor before taking it late. It can
/// still be answered until its window closes (SRS 6.5 rules 4 and 4a).
const overdueAfter = Duration(hours: 2);

/// Home's four groups, each in time order (see [groupToday]).
typedef TodayGroups = ({
  List<Occurrence> now,
  List<Occurrence> overdue,
  List<Occurrence> upcoming,
  List<Occurrence> done,
});

/// Sorts today's doses by what the patient should do first:
/// - now: can be answered now, at most [overdueAfter] after its time;
/// - overdue: can still be answered, but more than [overdueAfter] late
///   (including yesterday's still-open doses);
/// - upcoming: everything else not answered yet, mostly doses not open yet;
/// - done: answered Taken or Skipped.
///
/// The group comes from the server's status, so a dose stays in its group
/// during its 5-second Undo period and moves to "done" only after the list
/// reloads.
TodayGroups groupToday(List<Occurrence> items, DateTime now) {
  final groups = (
    now: <Occurrence>[],
    overdue: <Occurrence>[],
    upcoming: <Occurrence>[],
    done: <Occurrence>[],
  );
  for (final o in items) {
    if (o.status == OccurrenceStatus.taken ||
        o.status == OccurrenceStatus.skipped) {
      groups.done.add(o);
    } else if (o.isOverdueAt(now, late: overdueAfter)) {
      groups.overdue.add(o);
    } else if (o.canAnswerAt(now)) {
      groups.now.add(o);
    } else {
      groups.upcoming.add(o);
    }
  }
  return groups;
}
