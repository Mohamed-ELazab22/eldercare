import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/features/dashboard/dashboard_models.dart';
import 'package:eldercare/features/dashboard/follow_up_section.dart';
import 'package:eldercare/features/records/patient_screen.dart';
import 'package:eldercare/l10n/app_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';

const _higher = {
  'patient_id': 'p1',
  'full_name': 'Sara Ali',
  'status': 'higher',
  'reasons': [
    {'code': 'taken_28d', 'value': 62, 'other': null},
    {'code': 'taken_7d', 'value': 50, 'other': null},
    {'code': 'evening_skip_28d', 'value': 75, 'other': null},
  ],
  'answered': null,
  'total': null,
};

const _moderate = {
  'patient_id': 'p2',
  'full_name': 'Hassan Omar',
  'status': 'moderate',
  'reasons': [
    {'code': 'doses_per_day_7d', 'value': 6, 'other': null},
    {'code': 'some_future_code', 'value': 1, 'other': null},
  ],
  'answered': null,
  'total': null,
};

const _quiet = {
  'patient_id': 'p3',
  'full_name': 'Mona Adel',
  'status': 'not_enough_data',
  'reasons': [],
  'answered': 3,
  'total': 13,
};

FakeBackend _backend(List<Map<String, dynamic>> patients) => FakeBackend()
  ..on('GET', '/profiles/me', (_) => FakeResponse.error(404, 'x'))
  ..on('GET', '/invitations', (_) => const FakeResponse(200, {'items': []}))
  ..on(
    'GET',
    '/dashboard/doctor/follow-up',
    (_) => FakeResponse(200, {
      'patients': patients,
      'mode': 'model',
      'trained_on': '2026-12-30',
    }),
  );

Future<void> _start(
  WidgetTester tester,
  FakeBackend backend,
  UserRole role, {
  String? language,
}) => pumpApp(
  tester,
  backend: backend,
  storage: MemoryTokenStorage(session('a', 'r', role: role)),
  languageStore: language == null ? null : MemoryLanguageStore(language),
);

Future<void> _showSection(WidgetTester tester) async {
  await tester.scrollUntilVisible(
    find.byKey(const Key('follow-up-note')),
    200,
    scrollable: find.byType(Scrollable).first,
  );
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('levels, neutral reasons, not enough data and the fixed note', (
    tester,
  ) async {
    await _start(
      tester,
      _backend([_higher, _moderate, _quiet]),
      UserRole.doctor,
    );
    await _showSection(tester);

    expect(find.text('May need a follow-up this week'), findsOneWidget);
    expect(find.text('Higher'), findsOneWidget);
    expect(find.text('Moderate'), findsOneWidget);
    expect(find.text('Not enough data'), findsOneWidget);
    expect(
      find.text('• 62% of answered doses taken over the last 4 weeks'),
      findsOneWidget,
    );
    expect(
      find.text('• Evening doses are more often recorded as not taken (75%)'),
      findsOneWidget,
    );
    expect(find.text('• 6 doses a day on the schedule'), findsOneWidget);
    // An unknown reason code is left out, never shown raw.
    expect(find.textContaining('some_future_code'), findsNothing);
    expect(
      find.text('3 of 13 doses answered in the last 7 days'),
      findsOneWidget,
    );
    expect(
      find.textContaining('not a validated clinical score'),
      findsOneWidget,
    );
    await expectAccessibleTapTargets(tester);
  });

  testWidgets('tapping a row opens the patient', (tester) async {
    await _start(tester, _backend([_higher]), UserRole.doctor);
    await _showSection(tester);
    await tester.tap(find.byKey(const Key('follow-up-p1')));
    await tester.pumpAndSettle();
    expect(
      tester.widget<PatientScreen>(find.byType(PatientScreen)).patientId,
      'p1',
    );
  });

  testWidgets('hidden when nobody is listed', (tester) async {
    await _start(tester, _backend([]), UserRole.doctor);
    expect(find.byKey(const Key('follow-up')), findsNothing);
  });

  testWidgets('formal Arabic on the doctor screen', (tester) async {
    await _start(
      tester,
      _backend([_higher, _quiet]),
      UserRole.doctor,
      language: 'ar',
    );
    await _showSection(tester);
    expect(find.text('قد يحتاج إلى متابعة هذا الأسبوع'), findsOneWidget);
    expect(find.text('أعلى'), findsOneWidget);
    expect(find.text('بيانات غير كافية'), findsOneWidget);
  });

  for (final role in [UserRole.patient, UserRole.physiotherapist]) {
    testWidgets('the ${role.name} app never asks for it', (tester) async {
      final backend = _backend([_higher]);
      await _start(tester, backend, role);
      expect(
        backend.requests.where((r) => r.path.contains('follow-up')),
        isEmpty,
      );
      expect(find.byKey(const Key('follow-up')), findsNothing);
    });
  }

  test(
    'no reason or label uses blaming words, calls a dose missed, or says safe',
    () {
      const banned = [
        'non-compliant',
        'noncompliant',
        'careless',
        'forgot',
        'fail',
        'bad',
        'missed',
        'safe',
        'risk score',
        'غير ملتزم',
        'مهمل',
        'نسي',
        'فشل',
        'سيئ',
        'فائت',
        'فاتت',
        'آمن',
      ];
      for (final locale in const [Locale('en'), Locale('ar')]) {
        final l10n = lookupAppLocalizations(locale);
        final texts = [
          l10n.followUpTitle,
          l10n.followUpHigher,
          l10n.followUpModerate,
          l10n.followUpNotEnoughData,
          l10n.followUpAnswered(3, 13),
          l10n.followUpNote,
          for (final code in const [
            'taken_7d',
            'taken_28d',
            'skipped_7d',
            'answer_rate_7d',
            'evening_skip_28d',
            'weekend_skip_28d',
            'delay_hours_7d',
            'medicines_7d',
            'doses_per_day_7d',
            'baseline_last_week',
          ])
            reasonText(l10n, FollowUpReason(code: code, value: 2))!,
        ];
        for (final text in texts) {
          for (final word in banned) {
            expect(
              text.toLowerCase().contains(word),
              isFalse,
              reason: '"$text" has "$word"',
            );
          }
        }
      }
    },
  );
}
