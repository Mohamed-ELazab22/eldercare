import 'package:eldercare/core/theme/app_colors.dart';
import 'package:eldercare/core/time/clock.dart';
import 'package:eldercare/features/home/week_summary.dart';
import 'package:eldercare/features/medications/medications_models.dart';
import 'package:eldercare/features/rehab/rehab_models.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';
import '../../support/medications_fixtures.dart';

/// Friday 18 December 2026, 11:00 in Cairo (09:00 UTC).
final _now = DateTime.utc(2026, 12, 18, 9);

/// A dose [back] days ago at 08:00 Cairo (06:00 UTC).
Map<String, dynamic> _dose(int back, String status, {int hour = 6}) =>
    occurrenceJson(at: DateTime.utc(2026, 12, 18 - back, hour), status: status);

Map<String, dynamic> _summary(List<Map<String, dynamic>> items) {
  int count(String s) => items.where((i) => i['status'] == s).length;
  return adherenceJson(
    totals: countsJson(
      taken: count('taken'),
      skipped: count('skipped'),
      notRecorded: count('not_recorded'),
    ),
    items: items,
  );
}

Map<String, dynamic> _exercise(int back, String status) => {
  'exercise_id': 'e$back',
  'referral_id': 'ref1',
  'scheduled_at': DateTime.utc(2026, 12, 18 - back, 8).toIso8601String(),
  'name': 'Sit to stand',
  'status': status,
};

UpcomingExercise _upcoming(int back, String status) =>
    UpcomingExercise.fromJson(_exercise(back, status));

void main() {
  group('adherenceWeek', () {
    test('Taken out of answered doses; Not Recorded is left out', () {
      final week = adherenceWeek(
        AdherenceSummary.fromJson(
          _summary([
            _dose(1, 'taken'),
            _dose(1, 'skipped', hour: 18),
            _dose(2, 'taken'),
            _dose(3, 'taken'),
            _dose(4, 'not_recorded'),
            _dose(4, 'not_recorded', hour: 18),
          ]),
        ),
        _now,
      );
      expect(week.percent, 75); // 3 of 4 answered, not 3 of 6
      expect(week.days, hasLength(7));
      // Oldest first, today last; a day with no answer has no bar.
      expect(week.days, [null, null, null, 1.0, 1.0, 0.5, null]);
    });

    test('too few answers: no percentage', () {
      final week = adherenceWeek(
        AdherenceSummary.fromJson(
          _summary([
            _dose(1, 'taken'),
            _dose(2, 'skipped'),
            for (var d = 1; d <= 6; d++) _dose(d, 'not_recorded', hour: 18),
          ]),
        ),
        _now,
      );
      expect(minAnsweredDoses, 3);
      expect(week.percent, isNull);
    });
  });

  group('exerciseWeek', () {
    test('days with at least one completed exercise', () {
      final week = exerciseWeek(
        [
          _upcoming(6, 'completed'),
          _upcoming(5, 'skipped'),
          _upcoming(3, 'completed'),
          _upcoming(3, 'completed'), // the same day counts once
          _upcoming(1, 'not_recorded'),
          _upcoming(0, 'completed'),
          _upcoming(8, 'completed'), // before the 7 days
        ],
        _now,
        'Africa/Cairo',
      );
      expect(week.planned, isTrue);
      expect(week.doneDays, 3);
    });

    test('nothing scheduled: not planned, so no "0 of 7"', () {
      final week = exerciseWeek(const [], _now, 'Africa/Cairo');
      expect(week.planned, isFalse);
    });
  });

  group('on the patient Home', () {
    Future<void> start(
      WidgetTester tester, {
      required List<Map<String, dynamic>> doses,
      List<Map<String, dynamic>> exercises = const [],
      double textScale = 1.0,
      String language = 'en',
    }) async {
      final backend = FakeBackend()
        ..on(
          'GET',
          '/profiles/me',
          (_) => FakeResponse(200, patientProfileJson()),
        )
        ..on(
          'GET',
          '/me/occurrences',
          (_) => FakeResponse(200, occurrenceListJson([], serverTime: _now)),
        )
        ..on('GET', '/patients/u1/adherence', (_) {
          return FakeResponse(200, _summary(doses));
        })
        ..on('GET', '/me/exercise-occurrences', (_) {
          return FakeResponse(200, {
            'items': exercises,
            'timezone': 'Africa/Cairo',
            'server_time': _now.toIso8601String(),
          });
        });
      await pumpApp(
        tester,
        backend: backend,
        storage: MemoryTokenStorage(session('a', 'r')),
        textScale: textScale,
        overrides: [clockProvider.overrideWithValue(() => _now)],
      );
      if (language != 'en') await setLanguage(tester, language);
    }

    final week = [
      for (var d = 1; d <= 6; d++) _dose(d, d == 2 ? 'skipped' : 'taken'),
      _dose(3, 'not_recorded', hour: 18),
    ];

    testWidgets('two cards side by side: percentage and "4 of 7"', (
      tester,
    ) async {
      await start(
        tester,
        doses: week,
        exercises: [
          for (final d in [6, 4, 2, 1]) _exercise(d, 'completed'),
          _exercise(0, 'skipped'),
        ],
      );
      expect(find.text('Medicines'), findsOneWidget);
      expect(find.text('83%'), findsOneWidget); // 5 of 6 answered
      expect(find.byKey(const Key('adherence-bars')), findsOneWidget);
      expect(find.text('Exercises'), findsOneWidget);
      expect(find.text('4 of 7'), findsOneWidget);
      final medicines = tester.getRect(
        find.byKey(const Key('adherence-summary')),
      );
      final exercisesCard = tester.getRect(
        find.byKey(const Key('exercises-summary')),
      );
      expect(medicines.top, exercisesCard.top);
      expect(medicines.height, exercisesCard.height);
    });

    testWidgets('neutral colours only: no alert or warning colour', (
      tester,
    ) async {
      await start(
        tester,
        doses: [for (var d = 1; d <= 6; d++) _dose(d, 'skipped')],
      );
      expect(find.text('0%'), findsOneWidget);
      final colours = <Color?>[
        for (final e
            in find
                .descendant(
                  of: find.byKey(const Key('week-summary')),
                  matching: find.byType(Text),
                )
                .evaluate())
          (e.widget as Text).style?.color,
      ];
      expect(colours, isNot(contains(AppColors.alert)));
      expect(colours, isNot(contains(AppColors.warning)));
    });

    testWidgets('too few answers and no exercises: dashes, no blame', (
      tester,
    ) async {
      await start(
        tester,
        doses: [_dose(1, 'taken'), _dose(2, 'not_recorded')],
        language: 'ar',
      );
      expect(find.text('—'), findsNWidgets(2));
      expect(find.text('لسه مفيش بيانات كفاية'), findsOneWidget);
      expect(find.text('مفيش تمارين مطلوبة الأيام دي'), findsOneWidget);
      expect(find.byKey(const Key('adherence-bars')), findsNothing);
    });

    testWidgets('stacked at large text (2x), no overflow', (tester) async {
      await start(tester, doses: week, textScale: 2.0);
      expect(tester.takeException(), isNull);
      await scrollTo(tester, find.byKey(const Key('adherence-summary')));
      final medicines = tester.getRect(
        find.byKey(const Key('adherence-summary')),
      );
      await scrollTo(tester, find.byKey(const Key('exercises-summary')));
      final exercisesCard = tester.getRect(
        find.byKey(const Key('exercises-summary')),
      );
      expect(tester.takeException(), isNull);
      // One above the other, each the full width inside the 20 dp padding.
      expect(medicines.width, 411 - 2 * 20);
      expect(exercisesCard.left, medicines.left);
      expect(exercisesCard.width, medicines.width);
    });

    testWidgets('a card whose data fails is left out; the other stays', (
      tester,
    ) async {
      final backend = FakeBackend()
        ..on(
          'GET',
          '/profiles/me',
          (_) => FakeResponse(200, patientProfileJson()),
        )
        ..on(
          'GET',
          '/patients/u1/adherence',
          (_) => FakeResponse.error(503, 'unavailable'),
        );
      await pumpApp(
        tester,
        backend: backend,
        storage: MemoryTokenStorage(session('a', 'r')),
        overrides: [clockProvider.overrideWithValue(() => _now)],
      );
      expect(find.byKey(const Key('adherence-summary')), findsNothing);
      expect(find.byKey(const Key('exercises-summary')), findsOneWidget);
    });
  });
}
