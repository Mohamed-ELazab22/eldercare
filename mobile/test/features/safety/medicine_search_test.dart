import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/features/home/home_screen.dart';
import 'package:eldercare/features/safety/medicine_search_screen.dart';
import 'package:eldercare/features/safety/safety_models.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';
import '../../support/safety_fixtures.dart';

class CatalogBackend {
  CatalogBackend({
    this.aiAvailable = false,
    this.suggestions = const [],
    this.ingredientSuggestions = const [],
  }) {
    backend
      ..on('GET', '/profiles/me', (_) => FakeResponse.error(404, 'x'))
      ..on('GET', '/catalog/search', (r) {
        final query = r.queryParameters['q'] as String;
        return FakeResponse(200, {
          'query': query,
          'items': results[query] ?? <Object>[],
        });
      })
      ..on(
        'POST',
        '/catalog/suggest',
        (_) => FakeResponse(200, {
          'query': 'x',
          'available': aiAvailable,
          'label': 'AI suggestion',
          'items': suggestions,
        }),
      )
      ..on(
        'POST',
        '/catalog/ingredient-suggestions',
        (r) => FakeResponse(200, {
          'query': (r.data as Map)['query'],
          'available': aiAvailable,
          'label': 'AI suggestion',
          'items': ingredientSuggestions,
        }),
      )
      ..on('GET', '/catalog/ingredients', (r) {
        final query = r.queryParameters['q'] as String;
        return FakeResponse(200, {
          'query': query,
          'items': [
            for (final item in ingredientList)
              if ((item['name'] as String).toLowerCase().startsWith(query))
                item,
          ],
        });
      });
  }

  final List<Map<String, dynamic>> ingredientSuggestions;
  final ingredientList = <Map<String, dynamic>>[
    {'id': 'i1', 'name': 'Metformin'},
    {'id': 'i2', 'name': 'Sitagliptin'},
    {'id': 'i3', 'name': 'Vildagliptin-like'},
  ];

  final backend = FakeBackend();
  final bool aiAvailable;
  final List<Map<String, dynamic>> suggestions;
  final results = <String, List<Map<String, dynamic>>>{
    'cordarone': [
      matchJson(productJson(), confident: true),
      matchJson(genericJson()),
    ],
    'cord': [matchJson(productJson())],
  };

  List<String> get searched => [
    for (final r in backend.calls('/catalog/search'))
      r.queryParameters['q'] as String,
  ];
}

/// Opens the screen over the doctor's home. The list gets the popped choice.
Future<List<MedicineChoice?>> openSearch(
  WidgetTester tester,
  CatalogBackend catalog, {
  String language = 'en',
  double textScale = 1.0,
  String initialQuery = '',
  bool doctor = true,
}) async {
  await pumpApp(
    tester,
    backend: catalog.backend,
    storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
    textScale: textScale,
  );
  if (language != 'en') await setLanguage(tester, language);
  final popped = <MedicineChoice?>[];
  Navigator.of(tester.element(find.byType(HomeScreen)))
      .push<MedicineChoice>(
        MaterialPageRoute(
          builder: (_) => MedicineSearchScreen(
            initialQuery: initialQuery,
            allowFreeText: doctor,
            offerAiSuggestions: doctor,
          ),
        ),
      )
      .then(popped.add);
  await tester.pumpAndSettle();
  return popped;
}

Future<void> type(WidgetTester tester, String text) async {
  await tester.enterText(find.byKey(const Key('medicine-search')), text);
  await tester.pump(searchDelay);
  await tester.pumpAndSettle();
}

bool confirmEnabled(WidgetTester tester) =>
    tester
        .widget<FilledButton>(
          find.descendant(
            of: find.byKey(const Key('confirm-medicine')),
            matching: find.byType(FilledButton),
          ),
        )
        .onPressed !=
    null;

Future<void> confirm(WidgetTester tester) async {
  await tester.tap(find.byKey(const Key('confirm-medicine')));
  await tester.pumpAndSettle();
}

void main() {
  group('not in the list', notInListTests);

  testWidgets('searches once typing pauses, and not for one letter', (
    tester,
  ) async {
    final catalog = CatalogBackend();
    await openSearch(tester, catalog);
    final field = find.byKey(const Key('medicine-search'));

    await tester.enterText(field, 'c');
    await tester.pump(searchDelay);
    expect(catalog.searched, isEmpty);

    await tester.enterText(field, 'co');
    await tester.pump(const Duration(milliseconds: 100));
    await tester.enterText(field, 'cord');
    await tester.pump(searchDelay);
    await tester.pumpAndSettle();
    expect(catalog.searched, ['cord']);
  });

  testWidgets('a confident match is pre-selected but must be confirmed', (
    tester,
  ) async {
    final popped = await openSearch(tester, CatalogBackend());
    expect(confirmEnabled(tester), isFalse);

    await type(tester, 'cordarone');

    expect(popped, isEmpty);
    expect(find.byIcon(Icons.radio_button_checked), findsOneWidget);
    expect(
      find.text('Closest match. Check it before you confirm.'),
      findsOneWidget,
    );
    expect(
      find.text('Active ingredients: \u2066Amiodarone\u2069'),
      findsOneWidget,
    );
    expect(find.textContaining('Generic (active ingredient)'), findsOneWidget);

    await confirm(tester);
    expect((popped.single! as CatalogChoice).item.id, 'cat-cordarone');
  });

  testWidgets('without a confident match the user must select one', (
    tester,
  ) async {
    final popped = await openSearch(tester, CatalogBackend());
    await type(tester, 'cord');
    expect(confirmEnabled(tester), isFalse);

    await tester.tap(find.byKey(const Key('product-cat-cordarone')));
    await tester.pumpAndSettle();
    await confirm(tester);
    expect((popped.single! as CatalogChoice).item.id, 'cat-cordarone');
  });

  testWidgets('changing the text drops the old selection at once', (
    tester,
  ) async {
    await openSearch(tester, CatalogBackend());
    await type(tester, 'cordarone');
    expect(confirmEnabled(tester), isTrue);

    await tester.enterText(find.byKey(const Key('medicine-search')), 'cordx');
    await tester.pump();

    expect(confirmEnabled(tester), isFalse);
    expect(find.byKey(const Key('product-cat-cordarone')), findsNothing);
    await tester.pump(searchDelay);
    await tester.pumpAndSettle();
    expect(
      find.text('No medicine in the list matches this name.'),
      findsOneWidget,
    );
  });

  testWidgets('AI suggestions: a labelled section, never pre-selected', (
    tester,
  ) async {
    final catalog = CatalogBackend(
      aiAvailable: true,
      suggestions: [genericJson(id: 'cat-digoxin', name: 'Digoxin')],
    );
    final popped = await openSearch(tester, catalog);
    await type(tester, 'cord');
    expect(find.byKey(const Key('ai-suggestions')), findsNothing);
    await tester.pump(suggestDelay);
    await tester.pumpAndSettle();

    final section = find.byKey(const Key('ai-suggestions'));
    expect(
      find.descendant(of: section, matching: find.text('AI suggestion')),
      findsOneWidget,
    );
    expect(
      find.descendant(
        of: section,
        matching: find.byKey(const Key('ai-product-cat-digoxin')),
      ),
      findsOneWidget,
    );
    expect(confirmEnabled(tester), isFalse);

    await tester.tap(find.byKey(const Key('ai-product-cat-digoxin')));
    await tester.pumpAndSettle();
    await confirm(tester);
    expect((popped.single! as CatalogChoice).item.id, 'cat-digoxin');
  });

  testWidgets('no AI provider: no section, and it is asked only once', (
    tester,
  ) async {
    final catalog = CatalogBackend();
    await openSearch(tester, catalog);
    for (final text in ['cord', 'abc']) {
      await type(tester, text);
      await tester.pump(suggestDelay);
      await tester.pumpAndSettle();
    }

    expect(find.byKey(const Key('ai-suggestions')), findsNothing);
    expect(catalog.backend.calls('/catalog/suggest'), hasLength(1));
  });

  testWidgets('a confident match never asks the AI', (tester) async {
    final catalog = CatalogBackend(aiAvailable: true);
    await openSearch(tester, catalog);
    await type(tester, 'cordarone');
    await tester.pump(suggestDelay);

    expect(catalog.backend.calls('/catalog/suggest'), isEmpty);
  });

  testWidgets('free text: a warning first, then the name as typed', (
    tester,
  ) async {
    final popped = await openSearch(tester, CatalogBackend());
    await type(tester, ' Herbal mix ');
    await tester.tap(find.byKey(const Key('use-free-text')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('keep-free-text')));
    await tester.pumpAndSettle();

    expect(
      find.textContaining('interactions cannot be checked'),
      findsOneWidget,
    );
    expect(popped, isEmpty);
    await tester.tap(find.byKey(const Key('confirm-free-text')));
    await tester.pumpAndSettle();
    expect((popped.single! as FreeTextChoice).name, 'Herbal mix');
  });

  testWidgets('a patient gets no free-text choice and no AI request', (
    tester,
  ) async {
    final catalog = CatalogBackend(aiAvailable: true);
    await openSearch(tester, catalog, doctor: false, initialQuery: 'cord');
    await tester.pump(suggestDelay);
    await tester.pumpAndSettle();

    expect(catalog.searched, ['cord']); // the name already typed in the form
    expect(find.byKey(const Key('product-cat-cordarone')), findsOneWidget);
    expect(find.byKey(const Key('use-free-text')), findsNothing);
    expect(catalog.backend.calls('/catalog/suggest'), isEmpty);
  });

  testWidgets('a failed search shows the error and can be retried', (
    tester,
  ) async {
    final catalog = CatalogBackend();
    var failures = 1;
    catalog.backend.on('GET', '/catalog/search', (_) {
      if (failures-- > 0) return FakeResponse.error(500, 'x');
      return FakeResponse(200, {
        'query': 'cord',
        'items': [matchJson(productJson())],
      });
    });
    await openSearch(tester, catalog);
    await type(tester, 'cord');
    expect(find.byKey(const Key('search-error')), findsOneWidget);

    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('search-error')), findsNothing);
    expect(find.byKey(const Key('product-cat-cordarone')), findsOneWidget);
  });

  testWidgets('Arabic: the Arabic brand name first, right to left', (
    tester,
  ) async {
    await openSearch(
      tester,
      CatalogBackend(),
      language: 'ar',
      initialQuery: 'cordarone',
    );

    expect(
      find.text('\u2068كوردارون \u2068200 مجم\u2069\u2069'),
      findsOneWidget,
    );
    expect(
      directionOf(tester, find.byKey(const Key('product-cat-cordarone'))),
      TextDirection.rtl,
    );
  });

  for (final language in ['en', 'ar']) {
    testWidgets('large text (1.5x) has no overflow, $language', (tester) async {
      await openSearch(
        tester,
        CatalogBackend(aiAvailable: true, suggestions: [genericJson()]),
        language: language,
        textScale: 1.5,
        initialQuery: 'cord',
      );
      await tester.pump(suggestDelay);
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      await expectAccessibleTapTargets(tester);
    });
  }
}

// --- a medicine not in the list (ADR-036) -------------------------------------

const _sitagliptin = {'id': 'i2', 'name': 'Sitagliptin'};
const _metformin = {'id': 'i1', 'name': 'Metformin'};

Future<List<MedicineChoice?>> openNotInList(
  WidgetTester tester,
  CatalogBackend catalog, {
  String language = 'en',
}) async {
  final popped = await openSearch(tester, catalog, language: language);
  await type(tester, 'Foreign brand');
  await tester.tap(find.byKey(const Key('use-free-text')));
  await tester.pumpAndSettle();
  return popped;
}

Future<void> useChosen(WidgetTester tester) async {
  final button = find.byKey(const Key('use-chosen-ingredients'));
  await tester.dragUntilVisible(
    button,
    find.byType(ListView).last,
    const Offset(0, -200),
  );
  await tester.tap(button);
}

void notInListTests() {
  testWidgets('confirming the AI suggestion gives its ingredients', (
    tester,
  ) async {
    final catalog = CatalogBackend(
      aiAvailable: true,
      ingredientSuggestions: [_metformin, _sitagliptin],
    );
    final popped = await openNotInList(tester, catalog);

    expect(find.text('Not in our catalog'), findsOneWidget);
    expect(find.text('AI suggestion'), findsOneWidget);
    expect(find.byKey(const Key('ai-ingredients-question')), findsOneWidget);
    // Only the typed name is sent.
    expect(
      catalog.backend.calls('/catalog/ingredient-suggestions').single.data,
      {'query': 'Foreign brand'},
    );
    expect(popped, isEmpty); // nothing until the doctor confirms

    await tester.tap(find.byKey(const Key('confirm-ingredients')));
    await tester.pumpAndSettle();

    final choice = popped.single! as ConfirmedIngredientsChoice;
    expect(choice.name, 'Foreign brand');
    expect(choice.ingredientNames, ['Metformin', 'Sitagliptin']);
    expect(choice.fromAi, isTrue);
  });

  testWidgets('changing the suggestion picks from the ingredient list', (
    tester,
  ) async {
    final catalog = CatalogBackend(
      aiAvailable: true,
      ingredientSuggestions: [_sitagliptin],
    );
    final popped = await openNotInList(tester, catalog);
    await tester.tap(find.byKey(const Key('change-ingredients')));
    await tester.pumpAndSettle();

    // The suggestion is the starting point; the doctor removes it.
    expect(find.byKey(const Key('chosen-i2')), findsOneWidget);
    await tester.tap(find.byTooltip('Remove Sitagliptin'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('ingredient-search')), 'met');
    await tester.pump(searchDelay);
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('ingredient-i1')));
    await tester.pumpAndSettle();
    await useChosen(tester);
    await tester.pumpAndSettle();

    final choice = popped.single! as ConfirmedIngredientsChoice;
    expect(choice.ingredientIds, ['i1']);
    expect(choice.fromAi, isFalse);
  });

  testWidgets('without a suggestion the doctor chooses from the list', (
    tester,
  ) async {
    final popped = await openNotInList(tester, CatalogBackend());

    expect(find.byKey(const Key('ai-ingredients-none')), findsOneWidget);
    expect(find.byKey(const Key('confirm-ingredients')), findsNothing);
    await tester.dragUntilVisible(
      find.byKey(const Key('use-chosen-ingredients')),
      find.byType(ListView).last,
      const Offset(0, -200),
    );
    final use = find.descendant(
      of: find.byKey(const Key('use-chosen-ingredients')),
      matching: find.byType(FilledButton),
    );
    expect(tester.widget<FilledButton>(use).onPressed, isNull);

    await tester.enterText(find.byKey(const Key('ingredient-search')), 'sit');
    await tester.pump(searchDelay);
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('ingredient-i2')));
    await tester.pumpAndSettle();
    await useChosen(tester);
    await tester.pumpAndSettle();

    final choice = popped.single! as ConfirmedIngredientsChoice;
    expect(choice.ingredientNames, ['Sitagliptin']);
    expect(choice.fromAi, isFalse);
  });

  testWidgets('a name the list does not know shows that nothing matched', (
    tester,
  ) async {
    await openNotInList(tester, CatalogBackend());
    await tester.enterText(find.byKey(const Key('ingredient-search')), 'zz');
    await tester.pump(searchDelay);
    await tester.pumpAndSettle();
    expect(
      find.text('No ingredient in the list matches this name.'),
      findsOneWidget,
    );
  });

  testWidgets('the screen is in Arabic too', (tester) async {
    final catalog = CatalogBackend(
      aiAvailable: true,
      ingredientSuggestions: [_metformin],
    );
    await openNotInList(tester, catalog, language: 'ar');

    expect(find.text('غير موجود في دليلنا'), findsOneWidget);
    expect(find.text('اقتراح الذكاء الاصطناعي'), findsOneWidget);
    expect(find.text('نعم، أؤكد هذه المواد'), findsOneWidget);
    expect(
      find.text('الاحتفاظ به كنص حر (لا يُفحص في البيانات)'),
      findsOneWidget,
    );
    expect(tester.takeException(), isNull);
  });
}
