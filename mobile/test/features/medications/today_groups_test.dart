import 'package:eldercare/features/medications/medications_models.dart';
import 'package:eldercare/features/medications/today_provider.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/medications_fixtures.dart';

/// 11:00 in Cairo (09:00 UTC). A dose opens 1 hour before its time.
final _now = DateTime.utc(2026, 12, 18, 9);

Occurrence _dose(String id, DateTime at, {String status = 'due'}) =>
    Occurrence.fromJson(
      occurrenceJson(
        sourceId: id,
        at: at,
        status: status,
        respondedAt: status == 'due' ? null : '2026-12-18T07:10:00Z',
      ),
    );

void main() {
  test('open doses first, then late ones, then upcoming, then answered; '
      'time order kept', () {
    final yesterday = _dose('y', DateTime.utc(2026, 12, 17, 18)); // still open
    final early = _dose('a', DateTime.utc(2026, 12, 18, 5));
    final taken = _dose('b', DateTime.utc(2026, 12, 18, 6), status: 'taken');
    final late = _dose('c', DateTime.utc(2026, 12, 18, 9, 30)); // open: 30 min
    final skipped = _dose(
      'd',
      DateTime.utc(2026, 12, 18, 7),
      status: 'skipped',
    );
    final soon = _dose('e', DateTime.utc(2026, 12, 18, 10, 30)); // opens 10:30
    final evening = _dose('f', DateTime.utc(2026, 12, 18, 18));

    final groups = groupToday([
      yesterday,
      early,
      taken,
      skipped,
      late,
      soon,
      evening,
    ], _now);

    // 05:00 UTC is 4 hours late at 09:00 UTC: Overdue, like yesterday's.
    expect(groups.now, [late]);
    expect(groups.overdue, [yesterday, early]);
    expect(groups.upcoming, [soon, evening]);
    expect(groups.done, [taken, skipped]);
  });

  test('a dose moves from upcoming to now when its window opens', () {
    final dose = _dose('a', DateTime.utc(2026, 12, 18, 10, 30));
    expect(groupToday([dose], _now).upcoming, [dose]);
    final opened = _now.add(const Duration(minutes: 30));
    expect(groupToday([dose], opened).now, [dose]);
  });

  test('overdue starts just after 2 hours late', () {
    final dose = _dose('a', DateTime.utc(2026, 12, 18, 7)); // 2 h before _now
    expect(groupToday([dose], _now).now, [dose]);
    final later = _now.add(const Duration(minutes: 1));
    expect(groupToday([dose], later).overdue, [dose]);
  });
}
