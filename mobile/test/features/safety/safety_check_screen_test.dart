import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/features/home/home_screen.dart';
import 'package:eldercare/features/safety/safety_check_screen.dart';
import 'package:eldercare/features/safety/safety_models.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';
import '../../support/safety_fixtures.dart';

const _notes = {
  'en':
      'No findings means the demonstration source returned no match; '
      'it does not mean the combination is safe.',
  'ar':
      'عدم وجود نتائج يعني أن المصدر التجريبي لم يجد تطابقًا، '
      'ولا يعني أن الجمع بين الأدوية آمن.',
};
const _gapHeadline =
    'Not adequately covered by the data source — review manually';

/// Opens the panel over the doctor's home; the server answers [check].
Future<FakeBackend> openPanel(
  WidgetTester tester,
  Map<String, dynamic> check, {
  String language = 'en',
  double textScale = 1.0,
  FakeBackend? server,
}) async {
  final backend = server ?? FakeBackend();
  backend.on('GET', '/profiles/me', (_) => FakeResponse.error(404, 'x'));
  if (server == null) {
    backend.on(
      'POST',
      '/patients/p1/safety-checks',
      (_) => FakeResponse(201, check),
    );
  }
  await pumpApp(
    tester,
    backend: backend,
    storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
    textScale: textScale,
  );
  if (language != 'en') await setLanguage(tester, language);
  Navigator.of(tester.element(find.byType(HomeScreen))).push<SafetyOutcome>(
    MaterialPageRoute(
      builder: (_) => SafetyCheckScreen(
        patientId: 'p1',
        medicine: const FreeTextChoice('x'),
        onProceed: (_) async {},
      ),
    ),
  );
  await tester.pumpAndSettle();
  return backend;
}

/// Every text of the panel, gathered while scrolling to its end.
Future<Set<String>> allTexts(WidgetTester tester) async {
  final seen = <String>{};
  void collect() {
    for (final text in tester.widgetList<Text>(find.byType(Text))) {
      seen.add(text.data ?? text.textSpan?.toPlainText() ?? '');
    }
    for (final field in tester.widgetList<TextField>(find.byType(TextField))) {
      seen.add(field.decoration?.labelText ?? '');
      seen.add(field.decoration?.helperText ?? '');
    }
  }

  collect();
  final end = find.byKey(const Key('decision-cancel'));
  for (var i = 0; i < 60 && end.evaluate().isEmpty; i++) {
    await tester.drag(find.byType(ListView).last, const Offset(0, -250));
    await tester.pumpAndSettle();
    collect();
  }
  expect(end, findsOneWidget);
  return seen;
}

/// One result of each status, and one with everything at once.
final _results = {
  'no findings': checkJson(),
  'nothing compared': checkJson(compared: []),
  'incomplete': checkJson(gaps: [notCoveredJson()]),
  'everything': checkJson(
    compared: [existingJson(), sharedReminderRefJson()],
    findings: [
      findingJson(),
      findingJson(severity: 'moderate'),
      findingJson(severity: 'minor'),
      findingJson(severity: 'unknown'),
      findingJson(type: 'same_ingredient', severity: null),
      allergyFindingJson(),
    ],
    gaps: [
      notCoveredJson(),
      allergyGapJson(),
      allergyGapJson(reason: 'allergy_not_checked', allergen: 'Sulfa'),
      {'reason': 'allergies_not_shared'},
      {
        'reason': 'ingredient_not_in_source',
        'existing': existingJson(),
        'proposed_ingredient': 'A',
        'existing_ingredient': 'B',
        'missing': ['B'],
      },
      {
        'reason': 'unmapped_medication',
        'proposed': {'kind': 'free_text', 'name': 'x'},
        'existing': existingJson(name: 'Old tablets', ingredients: []),
      },
      {
        'reason': 'unlinked_shared_reminder',
        'existing': sharedReminderRefJson(ingredients: []),
      },
      {'reason': 'a_future_reason'},
    ],
    aiWarnings: [aiWarningJson()],
  ),
};

void main() {
  for (final MapEntry(key: name, value: check) in _results.entries) {
    testWidgets('"safe" appears only in the fixed note: $name', (tester) async {
      for (final language in ['en', 'ar']) {
        await tester.pumpWidget(const SizedBox());
        await openPanel(tester, check, language: language);
        final texts = await allTexts(tester);

        expect(texts, contains(_notes[language]));
        final word = language == 'en'
            ? RegExp(r'\bsafe\b', caseSensitive: false)
            : RegExp('آمن|أمان|مأمون');
        expect([
          for (final text in texts)
            if (text != _notes[language] && word.hasMatch(text)) text,
        ], isEmpty);
      }
    });
  }

  testWidgets('a finding shows both medicines, ingredients, level, source', (
    tester,
  ) async {
    await openPanel(tester, checkJson(findings: [findingJson()]));

    final card = find.byKey(const Key('finding-0'));
    for (final text in [
      'Drug interaction',
      'Severity: Major',
      'New: \u2068Cordarone \u2066200 mg\u2069\u2069',
      'Current: \u2068Marevan\u2069\n'
          'Prescribed by \u2068Dr. Omar Hassan\u2069',
      'Active ingredients: \u2066Amiodarone + Warfarin\u2069',
      'Source: DDInter. '
          '\u2066DDInter downloads retrieved 2026-12-18 (abc123)\u2069',
    ]) {
      expect(
        find.descendant(of: card, matching: find.text(text)),
        findsOneWidget,
        reason: text,
      );
    }
    await scrollTo(tester, find.byKey(const Key('unshared-not-included')));
    expect(
      find.text('Medicines the patient has not shared are not included.'),
      findsOneWidget,
    );
    await scrollTo(tester, find.textContaining('CC BY-NC-SA 4.0'));
  });

  testWidgets('gaps are listed next to findings', (tester) async {
    await openPanel(
      tester,
      checkJson(findings: [findingJson()], gaps: [notCoveredJson()]),
    );

    expect(find.text('Findings in the data source'), findsOneWidget);
    expect(find.byKey(const Key('findings-with-gaps')), findsOneWidget);
    await scrollTo(tester, find.byKey(const Key('gap-0')));
    expect(find.text(_gapHeadline), findsOneWidget);
    expect(
      find.text(
        'The source does not cover this pair: '
        '\u2066Amiodarone + Vitamin D\u2069.',
      ),
      findsOneWidget,
    );
  });

  testWidgets('gaps without findings: incomplete, never "no findings"', (
    tester,
  ) async {
    await openPanel(tester, checkJson(gaps: [notCoveredJson()]));

    expect(find.text('Incomplete check: review manually'), findsOneWidget);
    expect(find.text('No findings in the data source'), findsNothing);
    expect(find.text(_gapHeadline), findsOneWidget);
    expect(find.byKey(const Key('proceed-reason')), findsNothing);
  });

  testWidgets(
    'confirmed ingredients: shown for the new medicine and for a compared one',
    (tester) async {
      await openPanel(
        tester,
        checkJson(
          proposed: {
            'kind': 'confirmed_ingredients',
            'name': 'Brand Y',
            'ingredients': ['Nebivolol'],
            'ingredients_origin': 'doctor_selected',
          },
          compared: [
            {
              'kind': 'doctor_medication',
              'id': 'm2',
              'name': 'Brand X',
              'dosage': '1 tablet',
              'status': 'active',
              'prescriber': 'Dr. Two',
              'product_code': null,
              'ingredients': ['Lisinopril'],
              'ingredients_confirmed_by': 'Dr. Two',
              'ingredients_confirmed_at': '2026-12-28T10:00:00+00:00',
            },
          ],
          gaps: [notCoveredJson()],
        ),
      );

      expect(
        find.byKey(const Key('proposed-confirmed-ingredients')),
        findsOneWidget,
      );
      expect(find.textContaining('confirmed by you'), findsOneWidget);
      expect(find.text('Incomplete check: review manually'), findsOneWidget);
      await tester.dragUntilVisible(
        find.textContaining('Ingredients confirmed by'),
        find.byType(ListView).last,
        const Offset(0, -200),
      );
      expect(find.textContaining('Ingredients confirmed by'), findsOneWidget);
    },
  );

  group('therapeutic duplication', () {
    Map<String, dynamic> duplication() => {
      'finding_type': 'duplication',
      'proposed_ingredient': 'Amlodipine',
      'existing_ingredient': 'Verapamil',
      'existing_medication': existingJson(),
      'severity': null,
      'source': 'ddinter',
      'source_version': 'DDInter 2.0 pages fetched 2026-12-28',
      'drug_class': 'calcium channel blockers',
    };

    testWidgets('its own label, the class, no level and no reason needed', (
      tester,
    ) async {
      await openPanel(tester, checkJson(findings: [duplication()]));

      expect(find.text('Therapeutic duplication'), findsOneWidget);
      expect(
        find.text(
          'Both are in the same drug class: \u2066calcium channel blockers\u2069',
        ),
        findsOneWidget,
      );
      expect(find.textContaining('DDInter gives no level'), findsOneWidget);
      expect(find.text('Drug interaction'), findsNothing);
      expect(find.text('Findings in the data source'), findsOneWidget);
      expect(find.byKey(const Key('proceed-reason')), findsNothing);
    });

    testWidgets('next to an interaction of the same pair', (tester) async {
      await openPanel(
        tester,
        checkJson(
          findings: [
            findingJson(severity: 'moderate'),
            duplication(),
          ],
        ),
      );
      expect(find.text('Drug interaction'), findsOneWidget);
      await tester.dragUntilVisible(
        find.text('Therapeutic duplication'),
        find.byType(ListView).last,
        const Offset(0, -200),
      );
      expect(find.text('Therapeutic duplication'), findsOneWidget);
    });

    testWidgets('in Arabic', (tester) async {
      await openPanel(
        tester,
        checkJson(findings: [duplication()]),
        language: 'ar',
      );
      expect(find.text('ازدواج علاجي'), findsOneWidget);
      expect(find.byKey(const Key('finding-drug-class')), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  });

  testWidgets('the reason field appears for a Major finding only', (
    tester,
  ) async {
    for (final severity in ['moderate', 'minor', 'unknown', 'major']) {
      await tester.pumpWidget(const SizedBox());
      await openPanel(
        tester,
        checkJson(findings: [findingJson(severity: severity)]),
      );
      await scrollTo(tester, find.byKey(const Key('decision-proceed')));
      expect(
        find.byKey(const Key('proceed-reason')),
        severity == 'major' ? findsOneWidget : findsNothing,
        reason: severity,
      );
    }
  });

  group('allergy (ADR-034)', () {
    testWidgets('its own label, the allergy as written, the name-only limit', (
      tester,
    ) async {
      await openPanel(tester, checkJson(findings: [allergyFindingJson()]));

      final card = find.byKey(const Key('finding-0'));
      for (final text in [
        "Allergy in the patient's record",
        'Handled like a Major interaction: a reason is needed to proceed.',
        'New: \u2068Cordarone \u2066200 mg\u2069\u2069',
        'Recorded allergy, as written: \u2068Aspirin\u2069',
        'The active ingredient \u2066Acetylsalicylic acid\u2069 matches '
            'the name of the recorded allergy.',
        "Source: the patient's record (allergies). Matched by name only; "
            'related medicines (cross-reactivity) are not checked.',
      ]) {
        expect(
          find.descendant(of: card, matching: find.text(text)),
          findsOneWidget,
          reason: text,
        );
      }
      // Not a DDInter level, and not shown as a medicine the patient takes.
      expect(
        find.descendant(of: card, matching: find.text('Severity: Major')),
        findsNothing,
      );
      expect(
        find.descendant(of: card, matching: find.textContaining('Current:')),
        findsNothing,
      );
    });

    testWidgets('an allergy finding asks for a reason, like Major', (
      tester,
    ) async {
      await openPanel(tester, checkJson(findings: [allergyFindingJson()]));

      await scrollTo(tester, find.byKey(const Key('decision-proceed')));
      expect(find.byKey(const Key('proceed-reason')), findsOneWidget);
      expect(
        find.text(
          'A Major interaction or an allergy was found. '
          'Your reason is saved with the check.',
        ),
        findsOneWidget,
      );
    });

    testWidgets('unmatched, unchecked, not shared: gaps, never a finding', (
      tester,
    ) async {
      await openPanel(
        tester,
        checkJson(
          gaps: [
            allergyGapJson(),
            allergyGapJson(reason: 'allergy_not_checked', allergen: 'Sulfa'),
            {'reason': 'allergies_not_shared'},
          ],
        ),
      );

      expect(find.text('Incomplete check: review manually'), findsOneWidget);
      expect(find.text('No findings in the data source'), findsNothing);
      expect(find.text("Allergy in the patient's record"), findsNothing);
      expect(find.byKey(const Key('proceed-reason')), findsNothing);
      for (final (index, texts) in [
        [
          'Recorded allergy, as written: \u2068حساسية من البنسلين\u2069',
          'This allergy does not match the name of any active ingredient in '
              'the medicine list, so it was not checked.',
        ],
        [
          'Recorded allergy, as written: \u2068Sulfa\u2069',
          'The new medicine is free text, so it was not checked against this '
              'allergy.',
        ],
        [
          'The patient does not share medical records with you, so allergies '
              'were not checked.',
        ],
      ].indexed) {
        final card = find.byKey(Key('gap-$index'));
        await scrollTo(tester, card);
        for (final text in [_gapHeadline, ...texts]) {
          expect(
            find.descendant(of: card, matching: find.text(text)),
            findsOneWidget,
            reason: text,
          );
        }
      }
      // A gap that is not shared reveals nothing about allergies.
      expect(
        find.descendant(
          of: find.byKey(const Key('gap-2')),
          matching: find.textContaining('Recorded allergy'),
        ),
        findsNothing,
      );
    });
  });

  testWidgets('level Unknown says the source gives no severity', (
    tester,
  ) async {
    await openPanel(
      tester,
      checkJson(findings: [findingJson(severity: 'unknown')]),
    );

    expect(find.text('Severity not given by the source'), findsOneWidget);
  });

  testWidgets('AI warning: labelled, app text only, not a finding', (
    tester,
  ) async {
    await openPanel(
      tester,
      checkJson(gaps: [notCoveredJson()], aiWarnings: [aiWarningJson()]),
    );

    await scrollTo(tester, find.byKey(const Key('ai-warning-0')));
    final card = find.byKey(const Key('ai-warning-0'));
    expect(
      find.descendant(of: card, matching: find.text('AI warning, unverified')),
      findsOneWidget,
    );
    expect(
      find.descendant(
        of: card,
        matching: find.textContaining('This is not from the data source.'),
      ),
      findsOneWidget,
    );
    expect(find.textContaining('server text'), findsNothing);
    expect(find.byKey(const Key('finding-0')), findsNothing);
    expect(find.byKey(const Key('proceed-reason')), findsNothing);
  });

  testWidgets('no AI warning from the server: no AI text at all', (
    tester,
  ) async {
    await openPanel(tester, checkJson(gaps: [notCoveredJson()]));

    final texts = await allTexts(tester);
    expect(texts.where((t) => t.contains('AI ')), isEmpty);
  });

  testWidgets('a check that cannot run shows the error and a retry', (
    tester,
  ) async {
    var failures = 1;
    final server = FakeBackend()
      ..on(
        'POST',
        '/patients/p1/safety-checks',
        (_) => failures-- > 0
            ? FakeResponse.error(403, 'forbidden')
            : FakeResponse(201, checkJson()),
      );
    await openPanel(tester, const {}, server: server);
    expect(find.byKey(const Key('decision-proceed')), findsNothing);

    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('check-status')), findsOneWidget);
  });

  testWidgets('Arabic: right to left', (tester) async {
    await openPanel(
      tester,
      checkJson(findings: [findingJson()]),
      language: 'ar',
    );

    expect(find.text('الشدة: شديد'), findsOneWidget);
    expect(
      directionOf(tester, find.byKey(const Key('check-status'))),
      TextDirection.rtl,
    );
  });

  for (final language in ['en', 'ar']) {
    testWidgets('large text (1.5x) has no overflow, $language', (tester) async {
      await openPanel(
        tester,
        _results['everything']!,
        language: language,
        textScale: 1.5,
      );
      await allTexts(tester);
      expect(tester.takeException(), isNull);
      await expectAccessibleTapTargets(tester);
    });
  }
}
