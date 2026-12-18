import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/core/time/clock.dart';
import 'package:eldercare/features/records/records_models.dart'
    show formatApiDate;
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/care_fixtures.dart';
import '../../support/fake_backend.dart';
import '../../support/medications_fixtures.dart';
import '../../support/records_fixtures.dart' show items;

/// The signed-in doctor is u1; the linked patient is p1.
const _base = '/patients/p1';
final _now = DateTime.utc(2026, 12, 18, 12);

class DoctorMedsBackend {
  DoctorMedsBackend({this.scopes = const ['medical_records', 'medications']}) {
    backend
      ..on('GET', '/profiles/me', (_) => FakeResponse.error(404, 'x'))
      ..on('GET', '/invitations', (_) => const FakeResponse(200, {'items': []}))
      ..on(
        'GET',
        '/relationships',
        (_) => FakeResponse(200, {
          'items': [
            relationshipJson(
              scopes: scopes,
              counterpart: patientCounterpartJson(),
            ),
          ],
        }),
      )
      ..on('GET', '$_base/medications', (_) => FakeResponse(200, items(meds)))
      ..on(
        'GET',
        '$_base/personal-reminders',
        (_) => FakeResponse(200, items([reminderJson(shared: true)])),
      )
      ..on(
        'GET',
        '$_base/adherence',
        (_) => FakeResponse(
          200,
          adherenceJson(
            totals: countsJson(taken: 9, skipped: 2, notRecorded: 3),
            bySource: [
              sourceSummaryJson(taken: 6, notRecorded: 1),
              sourceSummaryJson(
                sourceType: 'personal_reminder',
                sourceId: 'r1',
                name: 'Vitamin D',
                taken: 3,
                skipped: 2,
                notRecorded: 2,
              ),
            ],
            items: [occurrenceJson(at: DateTime.utc(2026, 12, 18, 6))],
          ),
        ),
      )
      ..on('POST', '$_base/medications', (r) {
        final body = r.data as Map<String, dynamic>;
        final created = medicationJson(
          id: 'm9',
          prescriberId: 'u1',
          prescriberName: 'Dr. Mona Adel',
          name: body['entered_name'] as String,
          dosage: body['dosage'] as String,
        );
        meds.insert(0, created);
        return FakeResponse(201, created);
      })
      ..on('PATCH', '$_base/medications/m1', (r) {
        final body = r.data as Map<String, dynamic>;
        meds[0] = medicationJson(
          prescriberId: 'u1',
          prescriberName: 'Dr. Mona Adel',
          dosage: body['dosage'] as String? ?? '1 tablet',
        );
        return FakeResponse(200, meds[0]);
      })
      ..on('POST', '$_base/medications/m1/stop', (r) {
        meds[0] = medicationJson(
          prescriberId: 'u1',
          prescriberName: 'Dr. Mona Adel',
          state: 'stopped',
          stoppedAt: '2026-12-18T12:00:00Z',
          stoppedReason: (r.data as Map)['reason'] as String?,
        );
        return FakeResponse(200, meds[0]);
      });
  }

  final backend = FakeBackend();
  final List<String> scopes;
  final meds = [
    medicationJson(prescriberId: 'u1', prescriberName: 'Dr. Mona Adel'),
    medicationJson(
      id: 'm2',
      name: 'Metformin 500 mg',
      prescriberId: 'doc2',
      prescriberName: 'Dr. Omar Hassan',
    ),
    medicationJson(
      id: 'm3',
      name: 'Atorvastatin 20 mg',
      prescriberId: 'u1',
      prescriberName: 'Dr. Mona Adel',
      state: 'stopped',
      stoppedAt: '2026-12-10T10:00:00Z',
    ),
  ];

  List<String> get medicationRequests => [
    for (final r in backend.requests)
      if (r.path.startsWith('$_base/medications') ||
          r.path.startsWith('$_base/personal-reminders') ||
          r.path.startsWith('$_base/adherence'))
        r.path,
  ];
}

Future<void> openPatient(
  WidgetTester tester,
  DoctorMedsBackend doctor, {
  String language = 'en',
  double textScale = 1.0,
}) async {
  await pumpApp(
    tester,
    backend: doctor.backend,
    storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
    textScale: textScale,
    overrides: [clockProvider.overrideWithValue(() => _now)],
  );
  if (language != 'en') await setLanguage(tester, language);
  await scrollTo(tester, find.byKey(const Key('open-my-patients')));
  await tester.tap(find.byKey(const Key('open-my-patients')));
  await tester.pumpAndSettle();
  await scrollTo(tester, find.byKey(const Key('open-patient-r1')));
  await tester.tap(find.byKey(const Key('open-patient-r1')));
  await tester.pumpAndSettle();
}

Future<void> openMedications(
  WidgetTester tester,
  DoctorMedsBackend doctor, {
  String language = 'en',
  double textScale = 1.0,
}) async {
  await openPatient(tester, doctor, language: language, textScale: textScale);
  await scrollTo(tester, find.byKey(const Key('section-medications')));
  await tester.tap(find.byKey(const Key('section-medications')));
  await tester.pumpAndSettle();
}

Future<void> save(WidgetTester tester) async {
  await scrollTo(tester, find.byKey(const Key('save-record')));
  await tester.tap(find.byKey(const Key('save-record')));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('without the medications scope: locked, nothing requested', (
    tester,
  ) async {
    final doctor = DoctorMedsBackend(scopes: ['medical_records']);
    await openPatient(tester, doctor);

    await scrollTo(tester, find.byKey(const Key('section-medications')));
    expect(
      find.descendant(
        of: find.byKey(const Key('section-medications')),
        matching: find.text('Not shared by the patient'),
      ),
      findsOneWidget,
    );
    await tester.tap(find.byKey(const Key('section-medications')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('doctor-meds-section')), findsNothing);
    expect(doctor.medicationRequests, isEmpty);
  });

  testWidgets('every doctor\'s medications; buttons only on my active ones', (
    tester,
  ) async {
    await openMedications(tester, DoctorMedsBackend());

    expect(find.text('Doctor medications'), findsOneWidget);
    expect(find.text('Prescribed by Dr. Mona Adel'), findsWidgets);
    expect(find.byKey(const Key('edit-medication-m1')), findsOneWidget);
    expect(find.byKey(const Key('stop-medication-m1')), findsOneWidget);

    await scrollTo(tester, find.byKey(const Key('medication-m2')));
    expect(find.text('Prescribed by Dr. Omar Hassan'), findsOneWidget);
    expect(find.byKey(const Key('edit-medication-m2')), findsNothing);
    expect(find.byKey(const Key('stop-medication-m2')), findsNothing);

    await scrollTo(tester, find.byKey(const Key('medication-m3')));
    // My own, but stopped: cannot be changed or restarted.
    expect(find.text('Stopped on Dec 10, 2026'), findsOneWidget);
    expect(find.byKey(const Key('edit-medication-m3')), findsNothing);
  });

  testWidgets('shared reminders and their adherence are labelled unverified', (
    tester,
  ) async {
    await openMedications(tester, DoctorMedsBackend());

    await scrollTo(tester, find.byKey(const Key('shared-reminder-r1')));
    expect(find.text("Patient's own reminders"), findsOneWidget);
    expect(
      find.descendant(
        of: find.byKey(const Key('shared-reminder-r1')),
        matching: find.text('Patient-reported, unverified'),
      ),
      findsOneWidget,
    );

    await scrollTo(tester, find.byKey(const Key('source-r1')));
    expect(
      find.descendant(
        of: find.byKey(const Key('source-r1')),
        matching: find.text('Patient-reported, unverified'),
      ),
      findsOneWidget,
    );
    expect(find.text('Taken 3 · Skipped 2 · Not recorded 2'), findsOneWidget);
  });

  testWidgets('add a medication: the form sends name, dosage and schedule', (
    tester,
  ) async {
    final doctor = DoctorMedsBackend();
    await openMedications(tester, doctor);

    await tester.tap(find.byKey(const Key('add-medication')));
    await tester.pumpAndSettle();
    expect(
      find.text(
        'The name is saved as typed; it is not checked against a '
        'medication list yet.',
      ),
      findsOneWidget,
    );
    // No preview here: the doctor's phone may be in another zone.
    expect(find.byKey(const Key('next-reminders')), findsNothing);

    await tester.enterText(
      find.byKey(const Key('medication-name')),
      'Bisoprolol 5 mg',
    );
    await tester.enterText(
      find.byKey(const Key('medication-dosage')),
      '1 tablet',
    );
    await scrollTo(tester, find.byKey(const Key('add-time')));
    await tester.tap(find.byKey(const Key('add-time')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('OK'));
    await tester.pumpAndSettle();
    await save(tester);

    final post = doctor.backend
        .calls('$_base/medications')
        .singleWhere((r) => r.method == 'POST');
    final local = _now.toLocal();
    expect(post.data, {
      'entered_name': 'Bisoprolol 5 mg',
      'dosage': '1 tablet',
      'instructions': null,
      'schedule': {
        'kind': 'fixed_times',
        'times': ['08:00'],
        'days_of_week': [1, 2, 3, 4, 5, 6, 7],
        'start_date': formatApiDate(
          DateTime(local.year, local.month, local.day),
        ),
        'end_date': null,
      },
    });
    expect(find.text('Bisoprolol 5 mg'), findsOneWidget);
  });

  testWidgets('edit: the name is fixed; only the changed dosage is sent', (
    tester,
  ) async {
    final doctor = DoctorMedsBackend();
    await openMedications(tester, doctor);

    await tester.tap(find.byKey(const Key('edit-medication-m1')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('medication-name')), findsNothing);
    expect(find.byKey(const Key('medication-name-fixed')), findsOneWidget);

    await tester.enterText(
      find.byKey(const Key('medication-dosage')),
      '2 tablets',
    );
    await save(tester);

    expect(doctor.backend.calls('$_base/medications/m1').single.data, {
      'dosage': '2 tablets',
    });
    expect(find.text('2 tablets'), findsOneWidget);
  });

  testWidgets('stop: asks first, sends the reason, shows Stopped', (
    tester,
  ) async {
    final doctor = DoctorMedsBackend();
    await openMedications(tester, doctor);

    await tester.tap(find.byKey(const Key('stop-medication-m1')));
    await tester.pumpAndSettle();
    expect(find.text('Stop this medication?'), findsOneWidget);
    await tester.enterText(
      find.byKey(const Key('stop-reason')),
      'Side effects',
    );
    await tester.tap(find.byKey(const Key('confirm-stop-medication')));
    await tester.pumpAndSettle();

    expect(doctor.backend.calls('$_base/medications/m1/stop').single.data, {
      'reason': 'Side effects',
    });
    expect(find.text('Medication stopped'), findsOneWidget);
    expect(find.text('Reason: \u2068Side effects\u2069'), findsOneWidget);
    expect(find.byKey(const Key('stop-medication-m1')), findsNothing);
  });

  testWidgets('a refusal from the server is shown in the form', (tester) async {
    final doctor = DoctorMedsBackend();
    doctor.backend.on(
      'PATCH',
      '$_base/medications/m1',
      (_) => FakeResponse.error(403, 'not_prescriber'),
    );
    await openMedications(tester, doctor);

    await tester.tap(find.byKey(const Key('edit-medication-m1')));
    await tester.pumpAndSettle();
    await tester.enterText(
      find.byKey(const Key('medication-dosage')),
      '2 tablets',
    );
    await save(tester);

    expect(
      find.text(
        'Only the doctor who prescribed this medication can change it.',
      ),
      findsOneWidget,
    );
  });

  testWidgets('Arabic: right to left', (tester) async {
    await openMedications(tester, DoctorMedsBackend(), language: 'ar');

    expect(find.text('أدوية الأطباء'), findsOneWidget);
    expect(
      directionOf(tester, find.byKey(const Key('doctor-meds-section'))),
      TextDirection.rtl,
    );
  });

  for (final language in ['en', 'ar']) {
    testWidgets('large text (1.5x) has no overflow, $language', (tester) async {
      await openMedications(
        tester,
        DoctorMedsBackend(),
        language: language,
        textScale: 1.5,
      );
      await scrollTo(tester, find.byKey(const Key('source-r1')));

      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('tap targets are large enough and labelled', (tester) async {
    await openMedications(tester, DoctorMedsBackend());

    await expectAccessibleTapTargets(tester);
  });
}
