import 'package:eldercare/features/medications/medications_models.dart';
import 'package:eldercare/features/medications/reminder_planner.dart';
import 'package:eldercare/features/rehab/rehab_models.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/medications_fixtures.dart';

Occurrence occ(
  DateTime at, {
  String id = 'm1',
  String status = 'due',
  String sourceState = 'active',
  String sourceType = 'doctor_medication',
}) => Occurrence.fromJson(
  occurrenceJson(
    sourceType: sourceType,
    sourceId: id,
    at: at,
    status: status,
    sourceState: sourceState,
  ),
);

UpcomingExercise ex(DateTime at, {String id = 'e1', String status = 'due'}) =>
    UpcomingExercise(
      exerciseId: id,
      referralId: 'ref1',
      scheduledAt: at,
      name: 'Sit to stand',
      status: status,
    );

void main() {
  final now = DateTime.utc(2026, 12, 18, 9);

  test('due doses in the next 72 hours, in time order', () {
    final later = occ(now.add(const Duration(hours: 30)));
    final soon = occ(now.add(const Duration(hours: 1)), id: 'm2');

    final plan = planReminders([later, soon], now);

    expect(plan.map((p) => p.at), [soon.scheduledAt, later.scheduledAt]);
    expect(plan.first.id, reminderId(soon.key));
  });

  test('leaves out past, too-late, answered and ended doses', () {
    final plan = planReminders([
      occ(now.subtract(const Duration(minutes: 1))), // past
      occ(now.add(const Duration(hours: 73))), // beyond the window
      occ(now.add(const Duration(hours: 2)), status: 'taken'),
      occ(now.add(const Duration(hours: 3)), sourceState: 'stopped'),
      occ(now.add(const Duration(hours: 4)), sourceState: 'deleted'),
    ], now);

    expect(plan, isEmpty);
  });

  test('at most 50, the earliest ones', () {
    final many = [
      for (var i = 1; i <= 60; i++) occ(now.add(Duration(minutes: i * 30))),
    ];

    final plan = planReminders(many.reversed.toList(), now);

    expect(plan, hasLength(maxReminders));
    expect(plan.last.at, now.add(const Duration(minutes: 50 * 30)));
  });

  test('ids are stable, positive, even, and differ between doses', () {
    final a = occ(now.add(const Duration(hours: 1)));
    final b = occ(now.add(const Duration(hours: 2)));
    final reminder = occ(
      now.add(const Duration(hours: 1)),
      sourceType: 'personal_reminder',
    );

    expect(reminderId(a.key), reminderId(a.key));
    for (final id in [a, b, reminder].map((o) => reminderId(o.key))) {
      expect(id, greaterThan(0));
      expect(id, lessThan(1 << 31));
      expect(id.isEven, isTrue);
    }
    expect({
      reminderId(a.key),
      reminderId(b.key),
      reminderId(reminder.key),
    }, hasLength(3));
  });

  test('a "Remind me later" id is the odd neighbour of the dose id', () {
    final key = occ(now).key;

    expect(remindLaterId(key), reminderId(key) + 1);
    expect(isRemindLaterId(remindLaterId(key)), isTrue);
    expect(isRemindLaterId(reminderId(key)), isFalse);
  });

  test('the same id for the same dose on every run (known value)', () {
    // FNV-1a of a fixed key; if this changes, phones would hold duplicate
    // reminders after an update.
    // Worked out separately (FNV-1a, 32 bits, low bit cleared).
    expect(
      reminderId('doctor_medication:m1:2026-12-18T06:00:00.000Z'),
      2084644424,
    );
    expect(reminderId(''), 0x811c9dc5 & 0x7ffffffe);
  });

  group('exercise reminders (M12)', () {
    test('share the window with doses, in time order, marked as exercise', () {
      final dose = occ(now.add(const Duration(hours: 2)));
      final exercise = ex(now.add(const Duration(hours: 1)));

      final plan = planReminders([dose], now, exercises: [exercise]);

      expect(plan, [
        PlannedReminder(
          reminderId(exercise.key),
          exercise.scheduledAt,
          exercise: true,
        ),
        PlannedReminder(reminderId(dose.key), dose.scheduledAt),
      ]);
      expect(
        plan.first.key,
        'exercise:e1:${exercise.scheduledAt.toIso8601String()}',
      );
      expect(plan.last.key, dose.key);
    });

    test('only due exercise times inside the window', () {
      final plan = planReminders(
        [],
        now,
        exercises: [
          ex(now.subtract(const Duration(minutes: 1))),
          ex(now.add(const Duration(hours: 73))),
          ex(now.add(const Duration(hours: 1)), status: 'completed'),
          ex(now.add(const Duration(hours: 2)), status: 'skipped'),
        ],
      );

      expect(plan, isEmpty);
    });

    test('doses always win the limit: the latest exercises are dropped', () {
      // 45 doses late in the window, 10 exercises earlier than all of them.
      final doses = [
        for (var i = 0; i < 45; i++)
          occ(now.add(Duration(hours: 20, minutes: i * 30))),
      ];
      final exercises = [
        for (var i = 1; i <= 10; i++)
          ex(now.add(Duration(minutes: i * 30)), id: 'e$i'),
      ];

      final plan = planReminders(doses, now, exercises: exercises);

      expect(plan, hasLength(maxReminders));
      // Every dose is kept.
      expect(plan.where((p) => !p.exercise), hasLength(45));
      // The five earliest exercises fill the slots left.
      expect(plan.where((p) => p.exercise).map((p) => p.key), [
        for (final e in exercises.take(5)) e.key,
      ]);
    });

    test('with 50 doses, no exercise is planned', () {
      final doses = [
        for (var i = 1; i <= 50; i++) occ(now.add(Duration(minutes: i * 60))),
      ];
      final plan = planReminders(
        doses,
        now,
        exercises: [ex(now.add(const Duration(minutes: 5)))],
      );

      expect(plan, hasLength(maxReminders));
      expect(plan.any((p) => p.exercise), isFalse);
    });

    test('exercise and dose keys never share an id', () {
      final at = now.add(const Duration(hours: 1));
      final exercise = ex(at, id: 'm1');
      final dose = occ(at);

      expect(exercise.key, isNot(dose.key));
      expect(reminderId(exercise.key), isNot(reminderId(dose.key)));
      expect(isExerciseKey(exercise.key), isTrue);
      expect(isExerciseKey(dose.key), isFalse);
    });
  });
}
