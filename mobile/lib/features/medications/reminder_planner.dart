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

const reminderWindow = Duration(hours: 72);
const maxReminders = 50;
const remindLaterDelay = Duration(minutes: 15);

class PlannedReminder {
  const PlannedReminder(this.id, this.at);
  final int id;

  /// UTC.
  final DateTime at;

  @override
  bool operator ==(Object other) =>
      other is PlannedReminder && other.id == id && other.at == at;

  @override
  int get hashCode => Object.hash(id, at);

  @override
  String toString() => 'PlannedReminder($id, $at)';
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

/// The reminders to hold now, in time order.
List<PlannedReminder> planReminders(List<Occurrence> items, DateTime now) {
  final end = now.add(reminderWindow);
  final upcoming =
      items
          .where(
            (o) =>
                o.status == OccurrenceStatus.due &&
                o.sourceState == SourceState.active &&
                o.scheduledAt.isAfter(now) &&
                o.scheduledAt.isBefore(end),
          )
          .toList()
        ..sort((a, b) => a.scheduledAt.compareTo(b.scheduledAt));
  final seen = <int>{};
  return [
    for (final o in upcoming.take(maxReminders))
      if (seen.add(reminderId(o.key)))
        PlannedReminder(reminderId(o.key), o.scheduledAt),
  ];
}
