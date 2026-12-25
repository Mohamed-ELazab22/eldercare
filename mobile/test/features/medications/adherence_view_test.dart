import 'package:eldercare/core/time/clock.dart';
import 'package:eldercare/features/medications/medication_widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';
import '../../support/medications_fixtures.dart';

final _now = DateTime.utc(2026, 12, 18, 9);

FakeBackend adherenceBackend({bool empty = false}) => FakeBackend()
  ..on('GET', '/profiles/me', (_) => FakeResponse(200, patientProfileJson()))
  ..on(
    'GET',
    '/me/occurrences',
    (_) => FakeResponse(200, occurrenceListJson([])),
  )
  ..on('GET', '/patients/u1/adherence', (r) {
    final days = r.queryParameters['days'] as int;
    if (empty) return FakeResponse(200, adherenceJson(days: days));
    return FakeResponse(
      200,
      adherenceJson(
        days: days,
        totals: days == 7
            ? countsJson(taken: 17, skipped: 4, notRecorded: 5, due: 1)
            : countsJson(taken: 70, skipped: 9, notRecorded: 11),
        bySource: [
          sourceSummaryJson(taken: 12, skipped: 1, notRecorded: 3),
          sourceSummaryJson(
            sourceType: 'personal_reminder',
            sourceId: 'r1',
            name: 'Vitamin D',
            sourceState: 'deleted',
            taken: 5,
            skipped: 3,
            notRecorded: 2,
          ),
        ],
        items: [
          occurrenceJson(at: DateTime.utc(2026, 12, 18, 6)),
          occurrenceJson(
            at: DateTime.utc(2026, 12, 16, 6),
            status: 'not_recorded',
          ),
        ],
      ),
    );
  });

Future<void> openAdherence(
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
    overrides: [clockProvider.overrideWithValue(() => _now)],
  );
  if (language != 'en') await setLanguage(tester, language);
  await scrollTo(tester, find.byKey(const Key('open-adherence')));
  await tester.tap(find.byKey(const Key('open-adherence')));
  await tester.pumpAndSettle();
}

String countIn(WidgetTester tester, String key) => tester
    .widgetList<Text>(
      find.descendant(of: find.byKey(Key(key)), matching: find.byType(Text)),
    )
    .first
    .data!;

void main() {
  testWidgets('taken, skipped and not recorded are shown separately', (
    tester,
  ) async {
    await openAdherence(tester, adherenceBackend());

    expect(find.text('Adherence history'), findsOneWidget);
    expect(countIn(tester, 'count-taken'), '17');
    expect(countIn(tester, 'count-skipped'), '4');
    expect(countIn(tester, 'count-not-recorded'), '5');
    expect(countIn(tester, 'count-still-open'), '1');
    expect(
      find.text(
        'No answer was recorded in the app. '
        'This does not mean the dose was missed.',
      ),
      findsOneWidget,
    );
    // No single percentage or score anywhere.
    expect(find.textContaining('%'), findsNothing);
  });

  testWidgets('per medication, with the reminder labelled as such', (
    tester,
  ) async {
    await openAdherence(tester, adherenceBackend());

    await scrollTo(tester, find.byKey(const Key('source-r1')));
    expect(find.text('Taken 12 · Skipped 1 · Not recorded 3'), findsOneWidget);
    expect(find.text('Vitamin D (Deleted)'), findsOneWidget);
    expect(
      find.descendant(
        of: find.byKey(const Key('source-r1')),
        matching: find.text('Your reminder (not a prescription)'),
      ),
      findsOneWidget,
    );
  });

  testWidgets('switching to 30 days loads the 30-day summary', (tester) async {
    final backend = adherenceBackend();
    await openAdherence(tester, backend);

    await tester.tap(find.text('Last 30 days'));
    await tester.pumpAndSettle();

    expect(
      backend.calls('/patients/u1/adherence').map((r) => r.queryParameters),
      [
        {'days': 7},
        {'days': 30},
      ],
    );
    expect(countIn(tester, 'count-taken'), '70');
    expect(find.byKey(const Key('count-still-open')), findsNothing);
  });

  testWidgets('no doses: an empty state', (tester) async {
    await openAdherence(tester, adherenceBackend(empty: true));

    expect(find.text('No doses in this period.'), findsOneWidget);
  });

  testWidgets('Arabic: right to left', (tester) async {
    await openAdherence(tester, adherenceBackend(), language: 'ar');

    expect(find.text('سجل الالتزام'), findsOneWidget);
    expect(
      directionOf(tester, find.byKey(const Key('count-taken'))),
      TextDirection.rtl,
    );
  });

  for (final language in ['en', 'ar']) {
    testWidgets('large text (1.5x) has no overflow, $language', (tester) async {
      await openAdherence(
        tester,
        adherenceBackend(),
        language: language,
        textScale: 1.5,
      );
      await scrollTo(tester, find.byKey(const Key('source-r1')));

      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('tap targets are large enough and labelled', (tester) async {
    await openAdherence(tester, adherenceBackend());

    await expectAccessibleTapTargets(tester);
  });

  // One digit system per locale: Western digits in Arabic too, like the
  // times and dosages next to them (phone test review).
  testWidgets('counts use Western digits in both languages', (tester) async {
    Future<String> countIn(Locale locale) async {
      late String text;
      await tester.pumpWidget(
        Localizations(
          locale: locale,
          delegates: GlobalMaterialLocalizations.delegates,
          child: Builder(
            builder: (context) {
              text = formatCount(context, 24);
              return const SizedBox();
            },
          ),
        ),
      );
      return text;
    }

    expect(await countIn(const Locale('ar')), '24');
    expect(await countIn(const Locale('en')), '24');
  });
}
