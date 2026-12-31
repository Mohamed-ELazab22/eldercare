import 'package:eldercare/core/text/bidi.dart';
import 'package:eldercare/features/records/vitals_screen.dart';
import 'package:fl_chart/fl_chart.dart';
import 'package:eldercare/l10n/app_localizations_en.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';
import '../../support/records_fixtures.dart';

const _base = '/patients/u1';

String _daysAgo(int days) =>
    DateTime.now().subtract(Duration(days: days)).toUtc().toIso8601String();

/// A backend with blood-pressure readings: one by the patient (u1), one by a
/// doctor. Other types are empty unless given.
class VitalsBackend {
  VitalsBackend({List<Map<String, dynamic>>? bloodPressure}) {
    bp =
        bloodPressure ??
        [
          vitalJson(id: 'v1', measuredAt: _daysAgo(1)),
          vitalJson(
            id: 'v2',
            value: {'systolic': 142, 'diastolic': 91},
            measuredAt: _daysAgo(3),
            recorder: recorderJson(
              id: 'doc1',
              role: 'doctor',
              name: 'Dr. Omar',
            ),
          ),
        ];
    backend
      ..on('GET', '/profiles/me', (_) => FakeResponse.error(404, 'x'))
      ..on('GET', '$_base/vitals', (r) {
        final type = r.queryParameters['vital_type'];
        final list = type == 'blood_pressure' ? bp : other;
        return FakeResponse(200, {'items': list, 'total': list.length});
      })
      ..on('POST', '$_base/vitals', (r) {
        final body = r.data as Map;
        final created = vitalJson(
          id: 'v9',
          type: body['vital_type'] as String,
          value: (body['value'] as Map).cast<String, num>(),
          measuredAt: body['measured_at'] as String,
        );
        (body['vital_type'] == 'blood_pressure' ? bp : other).insert(
          0,
          created,
        );
        return FakeResponse(201, created);
      })
      ..on('DELETE', '$_base/vitals/v1', (_) {
        bp.removeWhere((v) => v['id'] == 'v1');
        return const FakeResponse(204);
      });
  }

  final backend = FakeBackend();
  late final List<Map<String, dynamic>> bp;
  final other = <Map<String, dynamic>>[];

  List<Map<String, dynamic>> get posts => [
    for (final r in backend.calls('$_base/vitals'))
      if (r.method == 'POST') (r.data as Map).cast<String, dynamic>(),
  ];
}

Future<void> openVitals(
  WidgetTester tester,
  VitalsBackend vitals, {
  double textScale = 1.0,
  String language = 'en',
}) async {
  await pumpApp(
    tester,
    backend: vitals.backend,
    storage: MemoryTokenStorage(session('a', 'r')),
    textScale: textScale,
  );
  if (language != 'en') await setLanguage(tester, language);
  await scrollTo(tester, find.byKey(const Key('open-my-records')));
  await tester.tap(find.byKey(const Key('open-my-records')));
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(const Key('section-vitals')));
  await tester.pumpAndSettle();
}

/// Scrolls a reading's button to the top of the list (out from under the
/// floating Add button), then taps it.
Future<void> tapReadingButton(WidgetTester tester, String key) async {
  final finder = find.byKey(Key(key));
  await scrollTo(tester, finder);
  await Scrollable.ensureVisible(tester.element(finder));
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

Future<void> openAddForm(WidgetTester tester) async {
  await tester.tap(find.byKey(const Key('add-record')));
  await tester.pumpAndSettle();
}

Future<void> saveForm(WidgetTester tester) async {
  await scrollTo(tester, find.byKey(const Key('save-record')));
  await tester.tap(find.byKey(const Key('save-record')));
  await tester.pumpAndSettle();
}

void main() {
  group('number input', () {
    final l10n = AppLocalizationsEn();

    test('Arabic digits and a decimal comma are read as numbers', () {
      expect(parseVitalNumber('٣٧٫٢'), 37.2);
      expect(parseVitalNumber('37,2'), 37.2);
      expect(parseVitalNumber(' 72 '), 72);
      expect(parseVitalNumber('۱۲۰'), 120);
      expect(parseVitalNumber(''), isNull);
      expect(parseVitalNumber('7a'), isNull);
      expect(parseVitalNumber('-5'), isNull);
    });

    String? check(String text, {bool decimals = false}) =>
        validateVitalNumber(l10n, text, min: 30, max: 43, decimals: decimals);

    test('the same limits and decimal rules as the server (SRS 6.7)', () {
      expect(check('36.6', decimals: true), isNull);
      expect(check('30'), isNull);
      expect(check('43'), isNull);
      expect(check('36.6'), 'Enter a whole number.');
      expect(check('36.65', decimals: true), 'Use at most one decimal place.');
      expect(check('29'), 'Enter a value between 30 and 43.');
      expect(check('44'), 'Enter a value between 30 and 43.');
      expect(check('abc'), 'Enter a number.');
    });
  });

  testWidgets('blood pressure: chart with two lines and a legend, then the '
      'readings with who added them', (tester) async {
    await openVitals(tester, VitalsBackend());

    expect(find.byKey(const Key('vital-chart')), findsOneWidget);
    expect(
      find.bySemanticsLabel(RegExp('Chart of 2 readings over the last 30')),
      findsOneWidget,
    );
    expect(find.text('Systolic (upper number)'), findsOneWidget);
    expect(find.text('Diastolic (lower number)'), findsOneWidget);
    // The axis edges get no extra label (an odd value such as 149 next to
    // 140, or two crowded dates).
    final titles = tester
        .widget<LineChart>(find.byType(LineChart))
        .data
        .titlesData;
    for (final side in [titles.leftTitles, titles.bottomTitles]) {
      expect(side.sideTitles.minIncluded, isFalse);
      expect(side.sideTitles.maxIncluded, isFalse);
    }
    expect(find.text('130/85 mmHg'), findsOneWidget);
    await scrollTo(tester, find.text('142/91 mmHg'));
    expect(find.text('142/91 mmHg'), findsOneWidget);
    expect(find.text('Added by you'), findsOneWidget);
    expect(
      find.text('Added by ${isolatedPart('Dr. Omar')} (doctor)'),
      findsOneWidget,
    );
    // Own reading: edit and delete. The doctor's reading: neither.
    expect(find.byKey(const Key('edit-v1')), findsOneWidget);
    expect(find.byKey(const Key('delete-v1')), findsOneWidget);
    expect(find.byKey(const Key('edit-v2')), findsNothing);
    expect(find.byKey(const Key('delete-v2')), findsNothing);
    // Never an interpretation of the values.
    expect(
      find.textContaining(
        RegExp(r'\b(normal|abnormal|high|low)\b', caseSensitive: false),
      ),
      findsNothing,
    );
    await expectAccessibleTapTargets(tester);
  });

  testWidgets('choosing a type and a period asks the server for exactly '
      'that', (tester) async {
    final vitals = VitalsBackend();
    vitals.other.add(
      vitalJson(
        id: 'hr1',
        type: 'heart_rate',
        value: {'value': 72},
        measuredAt: _daysAgo(2),
      ),
    );
    await openVitals(tester, vitals);

    await tester.tap(find.byKey(const Key('vital-type-heart_rate')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('period-7')));
    await tester.pumpAndSettle();

    final last = vitals.backend.calls('$_base/vitals').last.queryParameters;
    expect(last['vital_type'], 'heart_rate');
    expect(last['days'], 7);
    expect(find.text('72 beats/min'), findsOneWidget);
    expect(find.text('Systolic (upper number)'), findsNothing); // one line
  });

  testWidgets('no readings in the period', (tester) async {
    await openVitals(tester, VitalsBackend(bloodPressure: []));

    expect(find.text('No readings in this period.'), findsOneWidget);
    expect(find.byKey(const Key('vital-chart')), findsNothing);
  });

  testWidgets('adding blood pressure sends both numbers and the time in UTC, '
      'and the list shows it', (tester) async {
    final vitals = VitalsBackend();
    await openVitals(tester, vitals);
    await openAddForm(tester);

    await tester.enterText(find.byKey(const Key('systolic')), '135');
    await tester.enterText(find.byKey(const Key('diastolic')), '٨٨');
    await saveForm(tester);

    final sent = vitals.posts.single;
    expect(sent['vital_type'], 'blood_pressure');
    expect(sent['value'], {'systolic': 135, 'diastolic': 88});
    final at = DateTime.parse(sent['measured_at'] as String);
    expect(at.isUtc, isTrue);
    expect(DateTime.now().difference(at).inMinutes.abs(), lessThan(2));
    expect(find.text('135/88 mmHg'), findsOneWidget);
  });

  testWidgets('a decimal temperature is accepted; a decimal heart rate is '
      'not', (tester) async {
    final vitals = VitalsBackend();
    await openVitals(tester, vitals);
    await openAddForm(tester);

    await tester.tap(find.byKey(const Key('form-type-heart_rate')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('vital-value')), '72.5');
    await saveForm(tester);
    expect(find.text('Enter a whole number.'), findsOneWidget);
    expect(vitals.posts, isEmpty);

    await tester.tap(find.byKey(const Key('form-type-temperature')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('vital-value')), '37,4');
    await saveForm(tester);
    expect(vitals.posts.single['value'], {'value': 37.4});
    expect(vitals.posts.single['vital_type'], 'temperature');
  });

  testWidgets('out-of-range values and a lower number above the upper are '
      'refused before sending', (tester) async {
    final vitals = VitalsBackend();
    await openVitals(tester, vitals);
    await openAddForm(tester);

    await tester.enterText(find.byKey(const Key('systolic')), '300');
    await tester.enterText(find.byKey(const Key('diastolic')), '80');
    await saveForm(tester);
    expect(find.text('Enter a value between 60 and 260.'), findsOneWidget);

    await tester.enterText(find.byKey(const Key('systolic')), '90');
    await tester.enterText(find.byKey(const Key('diastolic')), '95');
    await saveForm(tester);
    expect(
      find.text('The upper number must be higher than the lower number.'),
      findsOneWidget,
    );
    expect(vitals.posts, isEmpty);
  });

  testWidgets('a server refusal is shown in the form', (tester) async {
    final vitals = VitalsBackend();
    vitals.backend.on(
      'POST',
      '$_base/vitals',
      (_) => FakeResponse.error(422, 'measured_in_future'),
    );
    await openVitals(tester, vitals);
    await openAddForm(tester);

    await tester.enterText(find.byKey(const Key('systolic')), '120');
    await tester.enterText(find.byKey(const Key('diastolic')), '80');
    await saveForm(tester);

    expect(
      find.text('The measurement time cannot be in the future.'),
      findsOneWidget,
    );
  });

  testWidgets('editing a reading sends only value and time (never the '
      'type)', (tester) async {
    final vitals = VitalsBackend();
    vitals.backend.on(
      'PATCH',
      '$_base/vitals/v1',
      (_) => FakeResponse(200, vitalJson(id: 'v1', measuredAt: _daysAgo(1))),
    );
    await openVitals(tester, vitals);

    await tapReadingButton(tester, 'edit-v1');
    expect(find.byKey(const Key('form-type-heart_rate')), findsNothing);
    await tester.enterText(find.byKey(const Key('systolic')), '128');
    await saveForm(tester);

    final sent = vitals.backend.calls('$_base/vitals/v1').single.data as Map;
    expect(sent.keys, unorderedEquals(['value', 'measured_at']));
    expect(sent['value'], {'systolic': 128, 'diastolic': 85});
  });

  testWidgets('deleting asks first, then removes the reading', (tester) async {
    final vitals = VitalsBackend();
    await openVitals(tester, vitals);

    await tapReadingButton(tester, 'delete-v1');
    await tester.tap(find.byKey(const Key('confirm-no')));
    await tester.pumpAndSettle();
    expect(vitals.backend.requests.where((r) => r.method == 'DELETE'), isEmpty);

    await tapReadingButton(tester, 'delete-v1');
    await tester.tap(find.byKey(const Key('confirm-delete')));
    await tester.pumpAndSettle();

    expect(vitals.backend.calls('$_base/vitals/v1').single.method, 'DELETE');
    expect(find.text('130/85 mmHg'), findsNothing);
    expect(find.text('Reading deleted'), findsOneWidget);
  });

  for (final language in ['en', 'ar']) {
    testWidgets('large text (1.5x) has no overflow, $language', (tester) async {
      await openVitals(
        tester,
        VitalsBackend(),
        textScale: 1.5,
        language: language,
      );
      expect(tester.takeException(), isNull);
      await openAddForm(tester);
      expect(tester.takeException(), isNull);
    });
  }
}
