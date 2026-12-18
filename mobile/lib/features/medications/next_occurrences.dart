import 'package:timezone/timezone.dart' as tz;

import 'medications_models.dart';

/// The next [count] dose times of [schedule] after [now], in [location].
///
/// Only for the "Next reminders" preview in the schedule editor, so the
/// patient sees what the schedule means before saving it. The server is the
/// source of truth for occurrences (SRS 6.5), and the phone's reminders are
/// made from the server's list, never from this function.
///
/// Same rules as the server: each local date from the start date to the end
/// date whose weekday is chosen, combined with each time; nothing before
/// [now] (a new schedule starts when it is saved, rule 1); a time that
/// lands on the same instant as another (daylight saving) counts once.
List<tz.TZDateTime> nextOccurrences(
  Schedule schedule,
  tz.Location location,
  DateTime now, {
  int count = 3,
}) {
  if (schedule.kind != ScheduleKind.fixedTimes || schedule.times.isEmpty) {
    return const [];
  }
  final localNow = tz.TZDateTime.from(now, location);
  final today = DateTime(localNow.year, localNow.month, localNow.day);
  var day = schedule.startDate.isAfter(today) ? schedule.startDate : today;
  final times = [
    for (final t in [...schedule.times]..sort())
      t.split(':').map(int.parse).toList(),
  ];
  final days = schedule.daysOfWeek.toSet();
  final found = <tz.TZDateTime>[];
  final seen = <int>{};

  // A year is enough: any schedule with a chosen weekday repeats weekly.
  for (var i = 0; i < 366 && found.length < count; i++) {
    final end = schedule.endDate;
    if (end != null && day.isAfter(end)) break;
    if (days.contains(day.weekday)) {
      for (final [hour, minute] in times) {
        final at = tz.TZDateTime(
          location,
          day.year,
          day.month,
          day.day,
          hour,
          minute,
        );
        if (at.isBefore(localNow)) continue;
        if (seen.add(at.millisecondsSinceEpoch)) found.add(at);
        if (found.length == count) break;
      }
    }
    // Calendar arithmetic (not "+24 hours"), so daylight saving never skips
    // or repeats a date.
    day = DateTime(day.year, day.month, day.day + 1);
  }
  return found;
}
