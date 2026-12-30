import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/features/home/home_screen.dart';
import 'package:eldercare/features/progress/progress_repository.dart';
import 'package:eldercare/features/progress/progress_screen.dart';
import 'package:eldercare/features/rehab/referral_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/care_fixtures.dart';
import '../../support/fake_backend.dart';
import '../rehab/rehab_screens_test.dart' show referralJson;
import '../../support/digits.dart';

Map<String, dynamic> _week(String start, String end, int t, int s, int n) => {
  'week_start': start,
  'week_end': end,
  'taken': t,
  'skipped': s,
  'not_recorded': n,
  'taken_percent': t + s == 0 ? null : (100 * t) ~/ (t + s),
};

List<Map<String, dynamic>> _weeks() => [
  for (var i = 0; i < 6; i++)
    _week('2026-11-0${i + 1}', '2026-11-0${i + 1}', 0, 0, 0),
  _week('2026-12-10', '2026-12-16', 2, 1, 1),
  _week('2026-12-17', '2026-12-23', 1, 0, 4),
];

String _ymd(DateTime d) => d.toIso8601String().substring(0, 10);

/// Eight weeks of mind exercise days: 0, 2, 5, 3, 7, 1, 4, 6 days played.
List<Map<String, dynamic>> mindWeeksJson() => [
  for (final (i, days) in [0, 2, 5, 3, 7, 1, 4, 6].indexed)
    {
      'week_start': _ymd(DateTime.utc(2026, 11, 4 + 7 * i)),
      'week_end': _ymd(DateTime.utc(2026, 11, 10 + 7 * i)),
      'days_played': days,
      'correct_percent': days >= 3 ? 70 + days : null,
    },
];

Map<String, dynamic> progressJson({
  bool medications = true,
  bool rehabilitation = true,
  bool medicalRecords = true,
}) => {
  'patient_id': 'p1',
  'timezone': 'Africa/Cairo',
  'shared': {
    'medications': medications,
    'rehabilitation': rehabilitation,
    'medical_records': medicalRecords,
  },
  'adherence': medications ? _weeks() : null,
  // M13: daily mind exercises (doctor, medical_records): weeks with 0-7 days,
  // a share only from 3 days on.
  'mind': medicalRecords ? mindWeeksJson() : null,
  'pain': rehabilitation
      ? [
          {
            'scheduled_at': '2026-12-20T06:00:00Z',
            'pain_level': 8,
            'exercise_name': 'Sit to stand',
            'referral_id': 'ref1',
          },
          {
            'scheduled_at': '2026-12-21T06:00:00Z',
            'pain_level': 4,
            'exercise_name': 'Sit to stand',
            'referral_id': 'ref1',
          },
        ]
      : null,
  'events': [
    if (rehabilitation)
      {
        'at': '2026-12-21T09:00:00Z',
        'kind': 'report_added',
        'label': 'progress_note',
        'actor_name': 'Omar Hassan',
        'referral_id': 'ref1',
      },
    if (rehabilitation)
      {
        'at': '2026-12-19T09:00:00Z',
        'kind': 'referral_accepted',
        'label': 'Omar Hassan',
        'actor_name': 'Omar Hassan',
        'referral_id': 'ref1',
      },
    if (medications)
      {
        'at': '2026-12-18T09:00:00Z',
        'kind': 'medication_added',
        'label': 'Synthetic Drug A',
        'actor_name': 'Dr. Mona Adel',
        'referral_id': null,
      },
  ],
};

FakeBackend _backend() => FakeBackend()
  ..on('GET', '/profiles/me', (_) => FakeResponse.error(404, 'x'))
  ..on('GET', '/invitations', (_) => const FakeResponse(200, {'items': []}));

Future<void> _open(
  WidgetTester tester,
  FakeBackend backend, {
  UserRole role = UserRole.doctor,
  ProgressSource source = const PatientSource('p1'),
  double textScale = 1.0,
}) async {
  await pumpApp(
    tester,
    backend: backend,
    storage: MemoryTokenStorage(session('a', 'r', role: role)),
    textScale: textScale,
  );
  Navigator.of(tester.element(find.byType(HomeScreen))).push(
    MaterialPageRoute<void>(
      builder: (_) =>
          PatientProgressScreen(source: source, patientName: 'Sara Ali'),
    ),
  );
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('doctor with both scopes: adherence chart with its numbers, '
      'pain chart, and the timeline', (tester) async {
    final backend = _backend()
      ..on(
        'GET',
        '/patients/p1/progress',
        (_) => FakeResponse(200, progressJson()),
      );
    await _open(tester, backend);

    expect(find.text('Medication adherence by week'), findsOneWidget);
    expect(
      find.bySemanticsLabel(
        RegExp('Chart of medication adherence over 8 weeks'),
      ),
      findsOneWidget,
    );
    await tester.tap(find.byKey(const Key('adherence-numbers')));
    await tester.pumpAndSettle();
    expect(
      find.textContaining('taken 2, skipped 1, not recorded 1'),
      findsOneWidget,
    );

    await scrollTo(tester, find.byKey(const Key('progress-pain')));
    final pain = tester.widget<Semantics>(find.byKey(const Key('pain-chart')));
    expect(
      pain.properties.label,
      'Chart of 2 pain ratings, 1 of them 7 or above.',
    );
    await scrollTo(tester, find.byKey(const Key('event-2')));
    expect(find.text('New report: Progress note'), findsOneWidget);
    expect(
      find.text('Referral accepted by \u2068Omar Hassan\u2069'),
      findsOneWidget,
    );
    expect(
      find.text('Medication added: \u2068Synthetic Drug A\u2069'),
      findsOneWidget,
    );
    expect(find.textContaining('By \u2068Dr. Mona Adel\u2069'), findsOneWidget);
  });

  testWidgets('parts the patient has not shared say so', (tester) async {
    final backend = _backend()
      ..on(
        'GET',
        '/patients/p1/progress',
        (_) => FakeResponse(200, progressJson(medications: false)),
      );
    await _open(tester, backend);
    // Adherence and, since M11, the food diary (same `medications` scope).
    expect(
      find.text('The patient has not shared this with you.'),
      findsNWidgets(2),
    );
    expect(backend.calls('/patients/p1/food-log'), isEmpty);
    expect(find.textContaining('Medication added'), findsNothing);
  });

  testWidgets('physiotherapist: no adherence section at all, pain and events '
      'of the referral', (tester) async {
    final backend = _backend()
      ..on(
        'GET',
        '/referrals/ref1/progress',
        (_) => FakeResponse(
          200,
          progressJson(medications: false, medicalRecords: false),
        ),
      );
    await _open(
      tester,
      backend,
      role: UserRole.physiotherapist,
      source: const ReferralSource('ref1'),
    );
    expect(find.byKey(const Key('progress-adherence')), findsNothing);
    // M13: never the mind exercise trend (ADR-039).
    expect(find.byKey(const Key('progress-mind')), findsNothing);
    expect(
      find.text('The patient has not shared this with you.'),
      findsNothing,
    );
    expect(find.byKey(const Key('pain-chart')), findsOneWidget);
    expect(backend.calls('/referrals/ref1/progress'), hasLength(1));
  });

  // --- M13: daily mind exercises (ADR-039) ---------------------------------

  testWidgets('doctor with medical_records: the mind trend, always under the '
      'fixed note; a week under 3 days shows its days but no share', (
    tester,
  ) async {
    final backend = _backend()
      ..on(
        'GET',
        '/patients/p1/progress',
        (_) => FakeResponse(200, progressJson()),
      );
    await _open(tester, backend);
    await scrollTo(tester, find.byKey(const Key('progress-mind')));
    expect(
      find.text(
        'Engagement data from simple in-app games. This is not a dementia '
        'test and not a diagnosis.',
      ),
      findsOneWidget,
    );
    expect(find.byKey(const Key('mind-chart')), findsOneWidget);
    await scrollTo(tester, find.byKey(const Key('mind-numbers')));
    await tester.tap(find.byKey(const Key('mind-numbers')));
    await tester.pumpAndSettle();
    expect(find.textContaining('6 of 7 days, 76% correct'), findsOneWidget);
    // One day played: the days, and no share-correct value at all.
    final oneDay = find.textContaining('1 of 7 days');
    expect(oneDay, findsOneWidget);
    expect((tester.widget<Text>(oneDay)).data, isNot(contains('%')));
  });

  testWidgets('doctor without medical_records: not shared, no numbers', (
    tester,
  ) async {
    final backend = _backend()
      ..on(
        'GET',
        '/patients/p1/progress',
        (_) => FakeResponse(200, progressJson(medicalRecords: false)),
      );
    await _open(tester, backend);
    await scrollTo(tester, find.byKey(const Key('progress-mind')));
    expect(
      find.descendant(
        of: find.byKey(const Key('progress-mind')),
        matching: find.text('The patient has not shared this with you.'),
      ),
      findsOneWidget,
    );
    expect(find.byKey(const Key('mind-chart')), findsNothing);
  });

  testWidgets('nothing answered and no pain yet', (tester) async {
    final empty = progressJson()
      ..['adherence'] = [
        for (final w in _weeks())
          {...w, 'taken': 0, 'skipped': 0, 'taken_percent': null},
      ]
      ..['pain'] = []
      ..['events'] = [];
    final backend = _backend()
      ..on('GET', '/patients/p1/progress', (_) => FakeResponse(200, empty));
    await _open(tester, backend);
    expect(find.text('No answered doses in the last 8 weeks.'), findsOneWidget);
    await scrollTo(tester, find.byKey(const Key('progress-events')));
    expect(find.text('No pain ratings in the last 8 weeks.'), findsOneWidget);
    expect(find.text('No events yet.'), findsOneWidget);
  });

  testWidgets('a failed load shows a retry', (tester) async {
    var fail = true;
    final backend = _backend()
      ..on('GET', '/patients/p1/progress', (_) {
        if (fail) return FakeResponse.error(403, 'forbidden');
        return FakeResponse(200, progressJson());
      });
    await _open(tester, backend);
    expect(find.text('Try again'), findsOneWidget);
    fail = false;
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('adherence-chart')), findsOneWidget);
  });

  testWidgets('Arabic, large text: right to left, no overflow', (tester) async {
    final backend = _backend()
      ..on(
        'GET',
        '/patients/p1/progress',
        (_) => FakeResponse(200, progressJson()),
      );
    await _open(tester, backend, textScale: 1.5);
    await setLanguage(tester, 'ar');
    final title = find.text('الالتزام بالأدوية أسبوعيًا');
    expect(directionOf(tester, title), TextDirection.rtl);
    // Chart values, chart dates and event times share one digit system.
    expect(arabicIndicTexts(tester), isEmpty);
    await scrollTo(tester, find.byKey(const Key('event-2')));
    expect(arabicIndicTexts(tester), isEmpty);
    expect(tester.takeException(), isNull);
  });

  testWidgets('the doctor opens it from the patient screen', (tester) async {
    final backend = _backend()
      ..on(
        'GET',
        '/relationships',
        (_) => FakeResponse(200, {
          'items': [
            relationshipJson(
              scopes: const ['rehabilitation'],
              counterpart: patientCounterpartJson(),
            ),
          ],
        }),
      )
      ..on(
        'GET',
        '/patients/p1/progress',
        (_) => FakeResponse(200, progressJson(medications: false)),
      );
    await pumpApp(
      tester,
      backend: backend,
      storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
    );
    await pushRoute(tester, '/doctor/patients/p1');
    await scrollTo(tester, find.byKey(const Key('section-progress')));
    await tester.tap(find.byKey(const Key('section-progress')));
    await tester.pumpAndSettle();
    expect(find.byType(PatientProgressScreen), findsOneWidget);
  });

  testWidgets('the physiotherapist opens it from an accepted referral', (
    tester,
  ) async {
    final backend = _backend()
      ..on(
        'GET',
        '/referrals/ref1',
        (_) => FakeResponse(200, referralJson(hasPlan: false)),
      )
      ..on(
        'GET',
        '/referrals/ref1/instructions',
        (_) => const FakeResponse(200, {'items': []}),
      )
      ..on(
        'GET',
        '/referrals/ref1/progress',
        (_) => FakeResponse(200, progressJson(medications: false)),
      );
    await pumpApp(
      tester,
      backend: backend,
      storage: MemoryTokenStorage(
        session('a', 'r', role: UserRole.physiotherapist),
      ),
    );
    Navigator.of(tester.element(find.byType(HomeScreen))).push(
      MaterialPageRoute<void>(
        builder: (_) => const ReferralScreen(referralId: 'ref1'),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('open-progress')));
    await tester.pumpAndSettle();
    expect(backend.calls('/referrals/ref1/progress'), hasLength(1));
  });
}
