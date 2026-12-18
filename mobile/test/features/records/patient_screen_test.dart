import 'package:eldercare/core/auth/session.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/care_fixtures.dart';
import '../../support/fake_backend.dart';
import '../../support/records_fixtures.dart';

/// The signed-in doctor is user u1; the linked patient is p1.
const _base = '/patients/p1';
final _patient = recorderJson(id: 'p1', role: 'patient', name: 'Sara Ali');
final _me = recorderJson(id: 'u1', role: 'doctor', name: 'Dr. Mona Adel');

class DoctorBackend {
  DoctorBackend({this.scopes = const ['medical_records']}) {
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
            relationshipJson(
              id: 'r2',
              status: 'terminated',
              counterpart: patientCounterpartJson(
                id: 'p2',
                name: 'Old Patient',
              ),
            ),
          ],
        }),
      )
      ..on(
        'GET',
        '$_base/history',
        (_) => FakeResponse(200, items([historyJson(recorder: _patient)])),
      )
      ..on(
        'GET',
        '$_base/diagnoses',
        (_) => FakeResponse(200, items(diagnoses)),
      )
      ..on('GET', '$_base/allergies', (_) => FakeResponse(200, items([])))
      ..on(
        'GET',
        '$_base/vitals',
        (_) => FakeResponse(200, {
          'items': [
            vitalJson(id: 'v1', recorder: _me, measuredAt: _hoursAgo(2)),
            vitalJson(id: 'v2', recorder: _patient, measuredAt: _hoursAgo(30)),
          ],
          'total': 2,
        }),
      )
      ..on(
        'GET',
        '$_base/documents',
        (_) => FakeResponse(200, {
          'items': [
            documentJson(id: 'doc-1', recorder: _me, title: 'Referral letter'),
            documentJson(id: 'doc-2', recorder: _patient),
          ],
        }),
      )
      ..on('POST', '$_base/diagnoses', (r) {
        final body = r.data as Map;
        final created = diagnosisJson(
          id: 'd9',
          title: body['title'] as String,
          diagnosedOn: body['diagnosed_on'] as String,
          notes: body['notes'] as String?,
          recorder: _me,
        );
        diagnoses.add(created);
        return FakeResponse(201, created);
      });
  }

  final backend = FakeBackend();
  List<String> scopes;
  final diagnoses = <Map<String, dynamic>>[];

  /// Paths of every records request (anything under /patients/p1).
  List<String> get recordRequests => [
    for (final r in backend.requests)
      if (r.path.startsWith(_base)) r.path,
  ];
}

String _hoursAgo(int hours) =>
    DateTime.now().subtract(Duration(hours: hours)).toUtc().toIso8601String();

Future<void> openPatient(
  WidgetTester tester,
  DoctorBackend doctor, {
  double textScale = 1.0,
  String language = 'en',
}) async {
  await pumpApp(
    tester,
    backend: doctor.backend,
    storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
    textScale: textScale,
  );
  if (language != 'en') await setLanguage(tester, language);
  await scrollTo(tester, find.byKey(const Key('open-my-patients')));
  await tester.tap(find.byKey(const Key('open-my-patients')));
  await tester.pumpAndSettle();
  await scrollTo(tester, find.byKey(const Key('open-patient-r1')));
  await tester.tap(find.byKey(const Key('open-patient-r1')));
  await tester.pumpAndSettle();
}

Future<void> openSection(WidgetTester tester, String name) async {
  await scrollTo(tester, find.byKey(Key('section-$name')));
  await tester.tap(find.byKey(Key('section-$name')));
  await tester.pumpAndSettle();
}

Finder notShared(String section) => find.descendant(
  of: find.byKey(Key('section-$section')),
  matching: find.text('Not shared by the patient'),
);

void main() {
  testWidgets('only active relationships can be opened', (tester) async {
    final doctor = DoctorBackend();
    await pumpApp(
      tester,
      backend: doctor.backend,
      storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
    );
    await tester.tap(find.byKey(const Key('open-my-patients')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('open-patient-r1')), findsOneWidget);
    expect(find.byKey(const Key('open-patient-r2')), findsNothing);
  });

  testWidgets('medical_records shared, documents not: record sections open; '
      'documents stays visible as "Not shared" and is never requested', (
    tester,
  ) async {
    final doctor = DoctorBackend();
    await openPatient(tester, doctor);

    expect(find.text('Sara Ali'), findsOneWidget);
    for (final s in ['history', 'diagnoses', 'allergies', 'vitals']) {
      expect(notShared(s), findsNothing, reason: s);
    }
    expect(notShared('documents'), findsOneWidget);

    await openSection(tester, 'documents'); // disabled: nothing happens
    expect(find.text('Upload document'), findsNothing);
    expect(doctor.recordRequests, isEmpty);

    await openSection(tester, 'history');
    expect(find.text('Type 2 diabetes'), findsOneWidget);
    expect(find.text('Added by the patient'), findsOneWidget);
    expect(find.byKey(const Key('edit-h1')), findsNothing); // not the recorder
    expect(find.byKey(const Key('add-record')), findsOneWidget);
    expect(doctor.recordRequests, ['$_base/history']);
    await expectAccessibleTapTargets(tester);
  });

  testWidgets('nothing shared: every section is locked and no record is '
      'requested', (tester) async {
    final doctor = DoctorBackend(scopes: const []);
    await openPatient(tester, doctor);

    for (final s in ['history', 'diagnoses', 'allergies', 'vitals']) {
      expect(notShared(s), findsOneWidget, reason: s);
    }
    await scrollTo(tester, notShared('documents'));
    expect(notShared('documents'), findsOneWidget);
    await openSection(tester, 'history');
    expect(doctor.recordRequests, isEmpty);
  });

  testWidgets('documents shared only: documents open, records are locked', (
    tester,
  ) async {
    final doctor = DoctorBackend(scopes: const ['documents']);
    await openPatient(tester, doctor);

    expect(notShared('history'), findsOneWidget);
    await openSection(tester, 'documents');

    expect(find.text('Referral letter'), findsOneWidget);
    expect(doctor.recordRequests, ['$_base/documents']);
    // The doctor may delete their own upload, not the patient's.
    expect(find.byKey(const Key('delete-doc-1')), findsOneWidget);
    expect(find.byKey(const Key('delete-doc-2')), findsNothing);
    expect(find.byKey(const Key('add-record')), findsOneWidget);
  });

  testWidgets('the scopes are read again when the screen opens', (
    tester,
  ) async {
    final doctor = DoctorBackend();
    await pumpApp(
      tester,
      backend: doctor.backend,
      storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
    );
    await tester.tap(find.byKey(const Key('open-my-patients')));
    await tester.pumpAndSettle();

    doctor.scopes = const []; // the patient turns sharing off meanwhile
    await scrollTo(tester, find.byKey(const Key('open-patient-r1')));
    await tester.tap(find.byKey(const Key('open-patient-r1')));
    await tester.pumpAndSettle();

    expect(notShared('history'), findsOneWidget);
    expect(doctor.recordRequests, isEmpty);
  });

  testWidgets('a patient the doctor is not connected to shows a notice, '
      'not records', (tester) async {
    final doctor = DoctorBackend();
    await pumpApp(
      tester,
      backend: doctor.backend,
      storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
    );

    await pushRoute(tester, '/doctor/patients/p2'); // relationship ended

    expect(
      find.text('You are no longer connected to this patient.'),
      findsOneWidget,
    );
    expect(find.byKey(const Key('section-history')), findsNothing);
    expect(
      doctor.backend.requests.where((r) => r.path.startsWith('/patients/')),
      isEmpty,
    );
  });

  testWidgets('the doctor adds a diagnosis with its date', (tester) async {
    final doctor = DoctorBackend();
    await openPatient(tester, doctor);
    await openSection(tester, 'diagnoses');
    expect(find.text('No diagnoses recorded yet.'), findsOneWidget);

    await tester.tap(find.byKey(const Key('add-record')));
    await tester.pumpAndSettle();
    await tester.enterText(
      find.byKey(const Key('diagnosis-title')),
      'Hypertension',
    );
    await tester.tap(find.byKey(const Key('save-record')));
    await tester.pumpAndSettle();
    expect(find.text('This field is required'), findsOneWidget); // no date

    await tester.tap(find.byKey(const Key('diagnosed-on')));
    await tester.pumpAndSettle();
    await tester.enterText(
      find.descendant(
        of: find.byType(Dialog),
        matching: find.byType(TextField),
      ),
      '11/20/2026',
    );
    await tester.tap(find.text('OK'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('save-record')));
    await tester.pumpAndSettle();

    final sent = doctor.backend
        .calls('$_base/diagnoses')
        .firstWhere((r) => r.method == 'POST')
        .data;
    expect(sent, {
      'title': 'Hypertension',
      'diagnosed_on': '2026-11-20',
      'notes': null,
    });
    expect(find.text('Hypertension'), findsOneWidget);
    expect(find.text('Added by you'), findsOneWidget);
    expect(find.byKey(const Key('edit-d9')), findsOneWidget);
  });

  testWidgets("vitals: the doctor can edit their own reading but never "
      "delete; the patient's reading is read-only", (tester) async {
    final doctor = DoctorBackend();
    await openPatient(tester, doctor);
    await openSection(tester, 'vitals');

    expect(find.byKey(const Key('vital-chart')), findsOneWidget);
    await scrollTo(tester, find.byKey(const Key('record-v2')));
    expect(find.byKey(const Key('edit-v1')), findsOneWidget);
    expect(find.byKey(const Key('delete-v1')), findsNothing);
    expect(find.byKey(const Key('edit-v2')), findsNothing);
    expect(find.byKey(const Key('delete-v2')), findsNothing);
    expect(find.text('Added by the patient'), findsOneWidget);
  });

  for (final language in ['en', 'ar']) {
    testWidgets('large text (1.5x) has no overflow, $language', (tester) async {
      await openPatient(
        tester,
        DoctorBackend(),
        textScale: 1.5,
        language: language,
      );
      expect(tester.takeException(), isNull);
      if (language == 'ar') {
        // Documents (and, since M4, medications) are not shared here.
        expect(
          find.descendant(
            of: find.byKey(const Key('section-documents')),
            matching: find.text('لم يشاركه المريض'),
          ),
          findsOneWidget,
        );
      }
    });
  }
}
