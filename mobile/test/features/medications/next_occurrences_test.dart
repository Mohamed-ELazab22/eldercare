import 'package:eldercare/core/time/time_zones.dart';
import 'package:eldercare/features/medications/medications_models.dart';
import 'package:eldercare/features/medications/next_occurrences.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:timezone/timezone.dart' as tz;

Schedule fixed(
  List<String> times, {
  List<int> days = allWeekdays,
  DateTime? start,
  DateTime? end,
}) => Schedule(
  kind: ScheduleKind.fixedTimes,
  times: times,
  daysOfWeek: days,
  startDate: start ?? DateTime(2026, 12, 1),
  endDate: end,
);

/// "2026-12-18 20:00" in the zone of each result.
List<String> local(List<DateTime> list) => [
  for (final d in list)
    '${d.year}-${d.month.toString().padLeft(2, '0')}-'
        '${d.day.toString().padLeft(2, '0')} '
        '${d.hour.toString().padLeft(2, '0')}:'
        '${d.minute.toString().padLeft(2, '0')}',
];

void main() {
  final cairo = locationFor('Africa/Cairo');
  // Friday 18 December 2026, 11:00 in Cairo (UTC+2 in winter).
  final now = DateTime.utc(2026, 12, 18, 9);

  test('the next times today, then tomorrow, in the profile zone', () {
    final result = nextOccurrences(fixed(['08:00', '20:00']), cairo, now);

    expect(local(result), [
      '2026-12-18 20:00',
      '2026-12-19 08:00',
      '2026-12-19 20:00',
    ]);
    expect(result.first.toUtc(), DateTime.utc(2026, 12, 18, 18));
  });

  test('only the chosen weekdays', () {
    // 1 = Monday, 5 = Friday.
    final result = nextOccurrences(fixed(['09:00'], days: [1, 5]), cairo, now);

    // Friday 09:00 today has already passed at 11:00.
    expect(local(result), [
      '2026-12-21 09:00',
      '2026-12-25 09:00',
      '2026-12-28 09:00',
    ]);
  });

  test('a future start date and an end date', () {
    final result = nextOccurrences(
      fixed(
        ['08:00'],
        start: DateTime(2027, 1, 10),
        end: DateTime(2027, 1, 11),
      ),
      cairo,
      now,
    );

    expect(local(result), ['2027-01-10 08:00', '2027-01-11 08:00']);
  });

  test('an end date in the past gives nothing', () {
    final result = nextOccurrences(
      fixed(['08:00'], end: DateTime(2026, 12, 17)),
      cairo,
      now,
    );

    expect(result, isEmpty);
  });

  test('as needed has no reminders', () {
    final schedule = Schedule(
      kind: ScheduleKind.asNeeded,
      startDate: DateTime(2026, 12, 1),
    );

    expect(nextOccurrences(schedule, cairo, now), isEmpty);
  });

  test('another zone gives other instants for the same local times', () {
    final result = nextOccurrences(
      fixed(['20:00']),
      locationFor('Asia/Riyadh'), // UTC+3
      now,
      count: 1,
    );

    expect(result.single.toUtc(), DateTime.utc(2026, 12, 18, 17));
  });

  test('daylight saving: a time that does not exist moves forward', () {
    // Egypt's clocks jump from 00:00 to 01:00 on the last Friday of April
    // (30 April 2027). The server turns 00:30 into 01:30 local (22:30 UTC
    // the day before), SRS 6.5 rule 8; the preview must agree.
    final result = nextOccurrences(
      fixed(['00:30'], start: DateTime(2027, 4, 30)),
      cairo,
      now,
      count: 2,
    );

    expect(result.first.toUtc(), DateTime.utc(2027, 4, 29, 22, 30));
    expect(local(result).first, '2027-04-30 01:30');
    // The next day is a normal day in summer time (UTC+3).
    expect(result.last.toUtc(), DateTime.utc(2027, 4, 30, 21, 30));
  });

  test('an unknown zone name falls back to UTC', () {
    expect(locationFor('Not/AZone'), same(tz.UTC));
  });
}
