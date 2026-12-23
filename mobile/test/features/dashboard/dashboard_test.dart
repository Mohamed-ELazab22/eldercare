import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/features/records/patient_screen.dart';
import 'package:eldercare/features/rehab/referral_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';

Map<String, dynamic> _doctorBoard({
  List<Map<String, dynamic>> low = const [],
  List<Map<String, dynamic>> unanswered = const [],
  int patients = 3,
  int notSharing = 0,
}) => {
  'low_adherence': low,
  'unanswered_today': unanswered,
  'patients': patients,
  'patients_not_sharing_medications': notSharing,
};

const _low = {
  'patient_id': 'p1',
  'full_name': 'Sara Ali',
  'taken': 3,
  'skipped': 3,
  'not_recorded': 5,
  'taken_percent': 50,
};

const _unanswered = {
  'patient_id': 'p2',
  'full_name': 'Hassan Omar',
  'unanswered': 2,
  'earliest_at': '2026-12-20T06:00:00Z',
};

Map<String, dynamic> _physioBoard({
  List<Map<String, dynamic>> pain = const [],
  List<Map<String, dynamic>> quiet = const [],
  int accepted = 2,
}) => {'high_pain': pain, 'no_answers': quiet, 'accepted_referrals': accepted};

const _pain = {
  'referral_id': 'ref1',
  'patient_name': 'Sara Ali',
  'exercise_name': 'Sit to stand',
  'pain_level': 8,
  'scheduled_at': '2026-12-20T06:00:00Z',
  'responded_at': '2026-12-20T06:10:00Z',
};

const _quiet = {
  'referral_id': 'ref2',
  'patient_name': 'Hassan Omar',
  'plan_title': 'Knee plan',
  'last_answer_at': null,
};

FakeBackend _backend() => FakeBackend()
  ..on('GET', '/profiles/me', (_) => FakeResponse.error(404, 'x'))
  ..on('GET', '/invitations', (_) => const FakeResponse(200, {'items': []}));

Future<void> _start(
  WidgetTester tester,
  FakeBackend backend,
  UserRole role, {
  double textScale = 1.0,
}) => pumpApp(
  tester,
  backend: backend,
  storage: MemoryTokenStorage(session('a', 'r', role: role)),
  textScale: textScale,
);

void main() {
  group('doctor', () {
    testWidgets('low adherence first, then doses not answered yet today; '
        'Not Recorded shown but not counted', (tester) async {
      final backend = _backend()
        ..on(
          'GET',
          '/dashboard/doctor',
          (_) => FakeResponse(
            200,
            _doctorBoard(low: [_low], unanswered: [_unanswered], notSharing: 1),
          ),
        );
      await _start(tester, backend, UserRole.doctor);

      expect(find.text('Low adherence (last 7 days)'), findsOneWidget);
      expect(
        find.textContaining('Took 3 of 6 answered doses (50%)'),
        findsOneWidget,
      );
      expect(
        find.textContaining('Not recorded: 5 (not counted)'),
        findsOneWidget,
      );
      expect(find.text('Not answered yet today'), findsOneWidget);
      expect(find.textContaining('Doses without an answer: 2'), findsOneWidget);
      final lowTop = tester.getTopLeft(find.byKey(const Key('dash-low-p1')));
      final waitingTop = tester.getTopLeft(
        find.byKey(const Key('dash-unanswered-p2')),
      );
      expect(lowTop.dy, lessThan(waitingTop.dy));
      expect(
        find.text('Patients who do not share medications with you: 1'),
        findsOneWidget,
      );
      await expectAccessibleTapTargets(tester);
    });

    testWidgets('tapping a patient opens their screen', (tester) async {
      final backend = _backend()
        ..on(
          'GET',
          '/dashboard/doctor',
          (_) => FakeResponse(200, _doctorBoard(low: [_low])),
        );
      await _start(tester, backend, UserRole.doctor);
      await tester.tap(find.byKey(const Key('dash-low-p1')));
      await tester.pumpAndSettle();
      final screen = tester.widget<PatientScreen>(find.byType(PatientScreen));
      expect(screen.patientId, 'p1');
    });

    testWidgets('all clear, and the first-run message without patients', (
      tester,
    ) async {
      final backend = _backend()
        ..on(
          'GET',
          '/dashboard/doctor',
          (_) => FakeResponse(200, _doctorBoard()),
        );
      await _start(tester, backend, UserRole.doctor);
      expect(
        find.text('No patient needs attention right now.'),
        findsOneWidget,
      );
    });

    testWidgets('a failed load shows a retry', (tester) async {
      var fail = true;
      final backend = _backend()
        ..on('GET', '/dashboard/doctor', (_) {
          if (fail) return FakeResponse.error(500, 'internal_error');
          return FakeResponse(200, _doctorBoard(patients: 0));
        });
      await _start(tester, backend, UserRole.doctor);
      expect(find.text('Try again'), findsOneWidget);
      fail = false;
      await tester.tap(find.text('Try again'));
      await tester.pumpAndSettle();
      expect(
        find.text('Your patients and referrals will appear here.'),
        findsOneWidget,
      );
    });

    testWidgets('Arabic and large text', (tester) async {
      final backend = _backend()
        ..on(
          'GET',
          '/dashboard/doctor',
          (_) => FakeResponse(
            200,
            _doctorBoard(low: [_low], unanswered: [_unanswered], notSharing: 2),
          ),
        );
      await _start(tester, backend, UserRole.doctor, textScale: 1.5);
      await setLanguage(tester, 'ar');
      final title = find.text('التزام منخفض (آخر 7 أيام)');
      await scrollTo(tester, title);
      expect(directionOf(tester, title), TextDirection.rtl);
      expect(tester.takeException(), isNull);
    });
  });

  group('physiotherapist', () {
    testWidgets('high pain first, then plans with no answers; tapping opens '
        'the referral', (tester) async {
      final backend = _backend()
        ..on(
          'GET',
          '/dashboard/physiotherapist',
          (_) =>
              FakeResponse(200, _physioBoard(pain: [_pain], quiet: [_quiet])),
        )
        ..on('GET', '/referrals/ref1', (_) => FakeResponse.error(403, 'x'));
      await _start(tester, backend, UserRole.physiotherapist);

      expect(find.text('High pain (7 or above)'), findsOneWidget);
      expect(
        find.textContaining('\u2068Sit to stand\u2069: pain 8/10'),
        findsOneWidget,
      );
      expect(find.text('No answers for 3 days'), findsOneWidget);
      expect(find.textContaining('No answers yet'), findsOneWidget);
      final painTop = tester.getTopLeft(find.byKey(const Key('dash-pain-0')));
      final quietTop = tester.getTopLeft(
        find.byKey(const Key('dash-quiet-ref2')),
      );
      expect(painTop.dy, lessThan(quietTop.dy));

      await tester.tap(find.byKey(const Key('dash-pain-0')));
      await tester.pumpAndSettle();
      expect(find.byType(ReferralScreen), findsOneWidget);
    });

    testWidgets('all clear with accepted referrals', (tester) async {
      final backend = _backend()
        ..on(
          'GET',
          '/dashboard/physiotherapist',
          (_) => FakeResponse(200, _physioBoard()),
        );
      await _start(tester, backend, UserRole.physiotherapist);
      expect(find.text('No plan needs attention right now.'), findsOneWidget);
    });

    testWidgets('large text (1.5x) has no overflow, ar', (tester) async {
      final backend = _backend()
        ..on(
          'GET',
          '/dashboard/physiotherapist',
          (_) =>
              FakeResponse(200, _physioBoard(pain: [_pain], quiet: [_quiet])),
        );
      await _start(tester, backend, UserRole.physiotherapist, textScale: 1.5);
      await setLanguage(tester, 'ar');
      expect(tester.takeException(), isNull);
    });
  });

  testWidgets('the patient home stays as it was: no dashboard', (tester) async {
    final backend = _backend();
    await _start(tester, backend, UserRole.patient);
    expect(backend.calls('/dashboard/doctor'), isEmpty);
    expect(backend.calls('/dashboard/physiotherapist'), isEmpty);
    expect(find.byKey(const Key('open-notifications')), findsOneWidget);
  });
}
