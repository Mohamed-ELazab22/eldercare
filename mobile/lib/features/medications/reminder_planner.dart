import '../rehab/rehab_models.dart' show UpcomingExercise;
import 'medications_models.dart';

/// Which reminders the phone should hold (plan step 5).
///
/// - A rolling window: doses in the next 72 hours, at most 50 (Android
///   limits how many alarms one app may hold).
/// - Only doses still to come that have no answer yet (status due) and whose
///   medication or reminder still runs.
/// - Each dose has a fixed notification id made from (source type, source
///   id, time), so the same dose always gets the same id and refreshing the
///   window never creates duplicates.
/// - Exercise times (M12) share the same window and the same limit. Doses
///   always come first: when doses and exercises together pass the limit,
///   the latest exercise reminders are dropped, never a dose.

const reminderWindow = Duration(hours: 72);
const maxReminders = 50;
const remindLaterDelay = Duration(minutes: 15);

class PlannedReminder {
  const PlannedReminder(
    this.id,
    this.at, {
    this.key = '',
    this.exercise = false,
  });
  final int id;

  /// UTC.
  final DateTime at;

  /// The occurrence key (the notification's payload).
  final String key;

  /// An exercise reminder rather than a dose reminder.
  final bool exercise;

  @override
  bool operator ==(Object other) =>
      other is PlannedReminder &&
      other.id == id &&
      other.at == at &&
      other.exercise == exercise;

  @override
  int get hashCode => Object.hash(id, at, exercise);

  @override
  String toString() =>
      'PlannedReminder($id, $at${exercise ? ', exercise' : ''})';
}

/// The notification id of a dose: an even positive 31-bit number made from
/// the occurrence key with the FNV-1a hash (stable on every phone and run).
/// Odd numbers are kept for "Remind me later" ([remindLaterId]).
int reminderId(String occurrenceKey) {
  var hash = 0x811c9dc5;
  for (final unit in occurrenceKey.codeUnits) {
    hash ^= unit;
    hash = (hash * 0x01000193) & 0xffffffff;
  }
  return hash & 0x7ffffffe;
}

/// The id of the one extra "Remind me later" notification for a dose.
int remindLaterId(String occurrenceKey) => reminderId(occurrenceKey) | 1;

bool isRemindLaterId(int id) => id.isOdd;

/// The reminders to hold now, in time order: doses first within the limit,
/// then exercises in the slots left (the earliest kept).
List<PlannedReminder> planReminders(
  List<Occurrence> items,
  DateTime now, {
  List<UpcomingExercise> exercises = const [],
}) {
  final end = now.add(reminderWindow);
  bool inWindow(DateTime at) => at.isAfter(now) && at.isBefore(end);

  final doses =
      items
          .where(
            (o) =>
                o.status == OccurrenceStatus.due &&
                o.sourceState == SourceState.active &&
                inWindow(o.scheduledAt),
          )
          .toList()
        ..sort((a, b) => a.scheduledAt.compareTo(b.scheduledAt));
  final seen = <int>{};
  final planned = [
    for (final o in doses.take(maxReminders))
      if (seen.add(reminderId(o.key)))
        PlannedReminder(reminderId(o.key), o.scheduledAt, key: o.key),
  ];

  final upcoming =
      exercises
          .where((e) => e.status == 'due' && inWindow(e.scheduledAt))
          .toList()
        ..sort((a, b) => a.scheduledAt.compareTo(b.scheduledAt));
  for (final e in upcoming) {
    if (planned.length >= maxReminders) break;
    if (seen.add(reminderId(e.key))) {
      planned.add(
        PlannedReminder(
          reminderId(e.key),
          e.scheduledAt,
          key: e.key,
          exercise: true,
        ),
      );
    }
  }
  return planned..sort((a, b) => a.at.compareTo(b.at));
}
