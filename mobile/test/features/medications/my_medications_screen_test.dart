import 'package:eldercare/core/text/bidi.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';
import '../../support/medications_fixtures.dart';
import '../../support/records_fixtures.dart' show items;
import '../../support/safety_fixtures.dart' show productJson;

/// Finds [text] where the app's time format may use a narrow no-break space
/// (U+202F) before AM/PM.
Finder findTime(String text) => find.byWidgetPredicate(
  (w) => w is Text && w.data?.replaceAll('\u202f', ' ') == text,
);

/// The signed-in test patient is u1.
FakeBackend medicationsBackend({
  List<Map<String, dynamic>>? medications,
  List<Map<String, dynamic>>? reminders,
  bool medicationsFail = false,
}) {
  final backend = FakeBackend()
    ..on('GET', '/profiles/me', (_) => FakeResponse.error(404, 'x'))
    ..on(
      'GET',
      '/patients/u1/medications',
      (_) => medicationsFail
          ? FakeResponse.error(500, 'internal_error')
          : FakeResponse(
              200,
              items(
                medications ??
                    [
                      medicationJson(),
                      medicationJson(
                        id: 'm2',
                        name: 'Metformin 500 mg',
                        state: 'stopped',
                        stoppedAt: '2026-12-10T10:00:00Z',
                        stoppedReason: 'Replaced',
                      ),
                    ],
              ),
            ),
    )
    ..on(
      'GET',
      '/personal-reminders',
      (_) => FakeResponse(
        200,
        items(
          reminders ??
              [
                reminderJson(shared: true),
                reminderJson(
                  id: 'r2',
                  name: 'Calcium',
                  dosageNote: null,
                  schedule: scheduleJson(times: ['21:00'], days: [1, 3, 5]),
                ),
              ],
        ),
      ),
    );
  return backend;
}

Future<void> openMyMedications(
  WidgetTester tester,
  FakeBackend backend, {
  String language = 'en',
  double textScale = 1.0,
}) async {
  await pumpApp(
    tester,
    backend: backend,
    storage: MemoryTokenStorage(session('a', 'r')),
    textScale: textScale,
  );
  if (language != 'en') await setLanguage(tester, language);
  await scrollTo(tester, find.byKey(const Key('open-my-medications')));
  await tester.tap(find.byKey(const Key('open-my-medications')));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('two separate sections: prescriptions, then my reminders', (
    tester,
  ) async {
    await openMyMedications(tester, medicationsBackend());

    expect(find.text('Prescribed by your doctor'), findsOneWidget);
    expect(find.text('Only your doctor can change these.'), findsOneWidget);
    expect(find.text('Amlodipine 5 mg'), findsOneWidget);
    expect(
      find.text('Prescribed by ${isolatedPart('Dr. Omar Hassan')}'),
      findsNWidgets(2),
    );
    expect(findTime('8:00 AM · 8:00 PM'), findsNWidgets(2));
    expect(find.text('Every day · From Dec 1, 2026'), findsWidgets);
    expect(find.text('Stopped on Dec 10, 2026'), findsOneWidget);
    expect(find.text('Reason: \u2068Replaced\u2069'), findsOneWidget);

    await scrollTo(tester, find.byKey(const Key('reminder-r2')));
    expect(find.text('My reminders (not prescriptions)'), findsOneWidget);
    expect(
      find.text('Reminders you added yourself. No doctor has checked them.'),
      findsOneWidget,
    );
    expect(find.text('Vitamin D'), findsOneWidget);
    expect(find.text('Shared with your doctors'), findsOneWidget);
    expect(find.text('Calcium'), findsOneWidget);
    expect(find.text('Mon, Wed, Fri · From Dec 1, 2026'), findsOneWidget);
    expect(find.text('Only you can see it'), findsOneWidget);
  });

  testWidgets('the patient gets no buttons to change a prescription', (
    tester,
  ) async {
    await openMyMedications(tester, medicationsBackend());

    expect(find.byKey(const Key('edit-medication-m1')), findsNothing);
    expect(find.byKey(const Key('stop-medication-m1')), findsNothing);
    expect(find.byKey(const Key('add-medication')), findsNothing);
  });

  testWidgets('empty states for both sections', (tester) async {
    await openMyMedications(
      tester,
      medicationsBackend(medications: [], reminders: []),
    );

    expect(find.text('No medications from your doctors yet.'), findsOneWidget);
    // The reminders section comes after the prescriptions section.
    final prescribedTop = tester
        .getTopLeft(find.byKey(const Key('prescribed-section')))
        .dy;
    final remindersTop = tester
        .getTopLeft(find.byKey(const Key('reminders-section')))
        .dy;
    expect(remindersTop, greaterThan(prescribedTop));
    await scrollTo(tester, find.text('You have not added any reminders.'));
    expect(find.text('You have not added any reminders.'), findsOneWidget);
  });

  testWidgets('a failed section shows its error and retries alone', (
    tester,
  ) async {
    var fail = true;
    final backend = medicationsBackend()
      ..on(
        'GET',
        '/patients/u1/medications',
        (_) => fail
            ? FakeResponse.error(500, 'internal_error')
            : FakeResponse(200, items([medicationJson()])),
      );
    await openMyMedications(tester, backend);

    expect(find.byKey(const Key('medications-error')), findsOneWidget);
    // The reminders still show.
    await scrollTo(tester, find.byKey(const Key('reminder-r1')));
    expect(find.text('Vitamin D'), findsOneWidget);

    fail = false;
    await scrollTo(
      tester,
      find.byKey(const Key('medications-error')),
      delta: -150,
    );
    await tester.tap(
      find.descendant(
        of: find.byKey(const Key('medications-error')),
        matching: find.text('Try again'),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('medications-error')), findsNothing);
    expect(find.text('Amlodipine 5 mg'), findsOneWidget);
    expect(backend.calls('/personal-reminders'), hasLength(1));
  });

  // Phone test review: catalog medicines were shown in English only.
  testWidgets('Arabic: a catalog medicine shows its Arabic name, English '
      'smaller underneath; free text keeps its name', (tester) async {
    final backend = medicationsBackend(
      medications: [
        medicationJson(
          name: 'Glucophage',
          product: productJson(name: 'Glucophage', nameAr: 'جلوكوفاج'),
        ),
        medicationJson(id: 'm2', name: 'My own pills'),
      ],
    );
    await openMyMedications(tester, backend, language: 'ar');
    final arabic = tester.widget<Text>(find.text('جلوكوفاج'));
    final english = tester.widget<Text>(find.text('Glucophage'));
    expect(english.style!.fontSize!, lessThan(arabic.style!.fontSize!));
    expect(find.text('My own pills'), findsOneWidget);
  });

  testWidgets('Arabic: right to left, Arabic section titles', (tester) async {
    await openMyMedications(tester, medicationsBackend(), language: 'ar');

    expect(find.text('أدوية كتبهالك دكتورك'), findsOneWidget);
    expect(
      directionOf(tester, find.byKey(const Key('prescribed-section'))),
      TextDirection.rtl,
    );
    await scrollTo(tester, find.byKey(const Key('reminders-section')));
    expect(find.text('تذكيراتي (مش روشتة)'), findsOneWidget);
  });

  for (final language in ['en', 'ar']) {
    testWidgets('large text (1.5x) has no overflow, $language', (tester) async {
      await openMyMedications(
        tester,
        medicationsBackend(),
        language: language,
        textScale: 1.5,
      );
      await scrollTo(tester, find.byKey(const Key('reminder-r2')));

      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('tap targets are large enough and labelled', (tester) async {
    await openMyMedications(tester, medicationsBackend());

    await expectAccessibleTapTargets(tester);
  });
}
