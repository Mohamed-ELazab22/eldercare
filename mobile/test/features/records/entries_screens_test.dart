import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/core/text/bidi.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';
import '../../support/records_fixtures.dart';

/// The signed-in patient is user u1 (see fake_backend.dart), patient p1 in
/// the URLs is therefore 'u1'.
const _base = '/patients/u1';

FakeBackend recordsBackend({
  List<Map<String, dynamic>>? history,
  List<Map<String, dynamic>> diagnoses = const [],
  List<Map<String, dynamic>> allergies = const [],
}) {
  final backend = FakeBackend()
    ..on('GET', '/profiles/me', (_) => FakeResponse.error(404, 'x'));
  final historyItems =
      history ??
      [
        historyJson(),
        historyJson(
          id: 'h2',
          category: 'surgery',
          description: 'Knee replacement',
          onsetDate: null,
          recorder: recorderJson(id: 'doc1', role: 'doctor', name: 'Dr. Omar'),
        ),
      ];
  backend
    ..on('GET', '$_base/history', (_) => FakeResponse(200, items(historyItems)))
    ..on('GET', '$_base/diagnoses', (_) => FakeResponse(200, items(diagnoses)))
    ..on('GET', '$_base/allergies', (_) => FakeResponse(200, items(allergies)));
  return backend;
}

Future<void> openRecords(
  WidgetTester tester,
  FakeBackend backend, {
  double textScale = 1.0,
}) async {
  await pumpApp(
    tester,
    backend: backend,
    storage: MemoryTokenStorage(session('a', 'r')),
    textScale: textScale,
  );
  await scrollTo(tester, find.byKey(const Key('open-my-records')));
  await tester.tap(find.byKey(const Key('open-my-records')));
  await tester.pumpAndSettle();
}

/// Taps the app bar back button (works in both languages, unlike pageBack,
/// which looks for the English tooltip).
Future<void> goBack(WidgetTester tester) async {
  await tester.tap(find.byType(BackButton).last);
  await tester.pumpAndSettle();
}

Future<void> openSection(WidgetTester tester, String name) async {
  await tester.tap(find.byKey(Key('section-$name')));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('the patient opens "My records" from home and sees the '
      'sections, all shared', (tester) async {
    await openRecords(tester, recordsBackend());

    expect(find.text('My records'), findsOneWidget);
    for (final s in ['history', 'diagnoses', 'allergies']) {
      expect(find.byKey(Key('section-$s')), findsOneWidget);
    }
    expect(find.text('Not shared by the patient'), findsNothing);
    await expectAccessibleTapTargets(tester);
  });

  testWidgets('history shows who added each entry; only own entries can be '
      'edited', (tester) async {
    await openRecords(tester, recordsBackend());
    await openSection(tester, 'history');

    expect(find.text('Type 2 diabetes'), findsOneWidget);
    expect(find.text('Chronic condition'), findsOneWidget);
    expect(find.text('Added by you'), findsOneWidget);
    expect(find.text('Knee replacement'), findsOneWidget);
    expect(
      find.text('Added by ${isolatedPart('Dr. Omar')} (doctor)'),
      findsOneWidget,
    );
    expect(find.byKey(const Key('edit-h1')), findsOneWidget);
    expect(find.byKey(const Key('edit-h2')), findsNothing);
    expect(find.byKey(const Key('add-record')), findsOneWidget);
  });

  testWidgets('adding a history entry sends it and reloads the list', (
    tester,
  ) async {
    final history = <Map<String, dynamic>>[];
    final backend = recordsBackend(history: history)
      ..on('POST', '$_base/history', (r) {
        final created = historyJson(
          id: 'h9',
          category: 'surgery',
          description: 'Appendectomy',
          onsetDate: null,
        );
        history.add(created);
        return FakeResponse(201, created);
      });
    await openRecords(tester, backend);
    await openSection(tester, 'history');
    expect(find.text('No medical history recorded yet.'), findsOneWidget);

    await tester.tap(find.byKey(const Key('add-record')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('category-surgery')));
    await tester.enterText(
      find.byKey(const Key('history-description')),
      '  Appendectomy ',
    );
    await tester.tap(find.byKey(const Key('save-record')));
    await tester.pumpAndSettle();

    expect(
      backend
          .calls('$_base/history')
          .firstWhere((r) => r.method == 'POST')
          .data,
      {
        'category': 'surgery',
        'description': 'Appendectomy',
        'onset_date': null,
      },
    );
    expect(find.text('Appendectomy'), findsOneWidget);
    expect(find.text('Saved'), findsOneWidget);
  });

  testWidgets('an empty description is refused before sending', (tester) async {
    final backend = recordsBackend(history: []);
    await openRecords(tester, backend);
    await openSection(tester, 'history');

    await tester.tap(find.byKey(const Key('add-record')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('save-record')));
    await tester.pumpAndSettle();

    expect(find.text('This field is required'), findsOneWidget);
    expect(backend.requests.where((r) => r.method == 'POST'), isEmpty);
  });

  testWidgets('editing an entry sends PATCH with the changed values; a '
      'server error is shown in the form', (tester) async {
    var fail = true;
    final backend = recordsBackend()
      ..on(
        'PATCH',
        '$_base/history/h1',
        (_) => fail
            ? FakeResponse.error(422, 'date_in_future')
            : FakeResponse(200, historyJson(description: 'Diabetes type 2')),
      );
    await openRecords(tester, backend);
    await openSection(tester, 'history');

    await tester.tap(find.byKey(const Key('edit-h1')));
    await tester.pumpAndSettle();
    expect(find.text('Type 2 diabetes'), findsOneWidget); // pre-filled
    await tester.enterText(
      find.byKey(const Key('history-description')),
      'Diabetes type 2',
    );
    await tester.tap(find.byKey(const Key('save-record')));
    await tester.pumpAndSettle();

    expect(find.text('The date cannot be in the future.'), findsOneWidget);
    expect(backend.calls('$_base/history/h1').single.data, {
      'category': 'chronic_condition',
      'description': 'Diabetes type 2',
      'onset_date': '2015-03-01',
    });

    fail = false;
    await tester.tap(find.byKey(const Key('save-record')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('save-record')), findsNothing); // form closed
  });

  testWidgets('the patient cannot add diagnoses or allergies, and is told '
      'that the doctor adds them', (tester) async {
    await openRecords(tester, recordsBackend());

    await openSection(tester, 'diagnoses');
    expect(
      find.text('No diagnoses yet. Diagnoses are added by your doctor.'),
      findsOneWidget,
    );
    expect(find.byKey(const Key('add-record')), findsNothing);

    await goBack(tester);
    await openSection(tester, 'allergies');
    expect(find.byKey(const Key('add-record')), findsNothing);
  });

  testWidgets('diagnoses and allergies show their details and the doctor '
      'who added them', (tester) async {
    await openRecords(
      tester,
      recordsBackend(
        diagnoses: [diagnosisJson()],
        allergies: [allergyJson(severity: 'severe')],
      ),
    );

    await openSection(tester, 'diagnoses');
    expect(find.text('Hypertension'), findsOneWidget);
    expect(find.text('Diagnosed on Nov 20, 2026'), findsOneWidget);
    expect(find.text('Follow up in 3 months'), findsOneWidget);
    expect(
      find.text('Added by ${isolatedPart('Dr. Omar')} (doctor)'),
      findsOneWidget,
    );
    expect(find.byKey(const Key('edit-d1')), findsNothing);

    await goBack(tester);
    await openSection(tester, 'allergies');
    expect(find.text('Penicillin'), findsOneWidget);
    expect(find.text('Reaction: Rash'), findsOneWidget);
    expect(find.text('Severity: Severe'), findsOneWidget);
  });

  testWidgets('a failed load offers retry', (tester) async {
    var fail = true;
    final backend = recordsBackend()
      ..on(
        'GET',
        '$_base/history',
        (_) => fail
            ? FakeResponse.error(503, 'x')
            : FakeResponse(200, items([historyJson()])),
      );
    await openRecords(tester, backend);
    await openSection(tester, 'history');
    expect(find.text('Try again'), findsOneWidget);

    fail = false;
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(find.text('Type 2 diabetes'), findsOneWidget);
  });

  for (final language in ['en', 'ar']) {
    testWidgets('large text (1.5x) has no overflow, $language', (tester) async {
      await openRecords(
        tester,
        recordsBackend(allergies: [allergyJson()]),
        textScale: 1.5,
      );
      await setLanguage(tester, language);
      await openSection(tester, 'history');
      await tester.tap(find.byKey(const Key('add-record')));
      await tester.pumpAndSettle();
      await goBack(tester);
      await goBack(tester);
      await openSection(tester, 'allergies');

      expect(tester.takeException(), isNull);
      if (language == 'ar') {
        expect(find.text('الحساسية'), findsWidgets);
      }
    });
  }

  test('the signed-in patient id matches the fixture recorder', () {
    expect(session('a', 'r').user.id, 'u1');
    expect(session('a', 'r').user.role, UserRole.patient);
  });
}
