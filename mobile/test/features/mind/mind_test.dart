import 'dart:convert';
import 'dart:io';

import 'package:eldercare/core/theme/app_colors.dart';
import 'package:eldercare/features/assistant/assistant_settings.dart';
import 'package:eldercare/features/mind/mind_content.dart';
import 'package:eldercare/features/mind/mind_repository.dart';
import 'package:eldercare/features/mind/mind_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';
import '../../support/medications_fixtures.dart' show patientProfileJson;

/// Daily mind exercises (M13, ADR-039): the patient's card and games.
///
/// The rules checked here: never a score, a number, red or ✗ for the
/// patient; a wrong pick only shows the right answer; the card is calm and
/// skippable; the Egyptian Arabic follows the profile gender; read aloud
/// works; and the screens hold at 2x text with elderly mode.

final _today = DateTime(2026, 12, 30, 10);
final _day = MindDay.forDate(_today);

FakeBackend _backend({
  String? gender = 'female',
  List<String> done = const [],
  List<Map<String, dynamic>>? saved,
}) => FakeBackend()
  ..on(
    'GET',
    '/profiles/me',
    (_) => FakeResponse(200, {...patientProfileJson(), 'gender': gender}),
  )
  ..on('GET', '/invitations', (_) => const FakeResponse(200, {'items': []}))
  ..on(
    'GET',
    '/me/mind-exercises',
    (_) => FakeResponse(200, {'date': '2026-12-30', 'done_games': done}),
  )
  ..on('POST', '/me/mind-exercises', (r) {
    saved?.add(r.data as Map<String, dynamic>);
    return FakeResponse(201, {'date': '2026-12-30', 'done_games': done});
  });

Future<void> _start(
  WidgetTester tester,
  FakeBackend backend, {
  String language = 'en',
  MemoryAssistantSettingsStore? store,
  FakeSpeech? speech,
  double textScale = 1.0,
  bool openGames = false,
}) async {
  await pumpApp(
    tester,
    backend: backend,
    storage: MemoryTokenStorage(session('a', 'r')),
    assistantStore:
        store ??
        MemoryAssistantSettingsStore(
          const AssistantSettings(largerTextAsked: true, noorIntroduced: true),
        ),
    speech: speech,
    textScale: textScale,
    overrides: [mindClockProvider.overrideWithValue(() => _today)],
  );
  if (language != 'en') await setLanguage(tester, language);
  if (openGames) await pushRoute(tester, '/patient/mind');
}

Future<void> _tap(WidgetTester tester, String key) async {
  await scrollTo(tester, find.byKey(Key(key)));
  expect(tester.takeException(), isNull, reason: key);
  await tester.tap(find.byKey(Key(key)));
  await tester.pumpAndSettle();
  expect(tester.takeException(), isNull, reason: key);
}

/// Nothing on screen is red or crossed out (ADR-039).
void _expectNoRed(WidgetTester tester) {
  final crosses = [Icons.close, Icons.cancel, Icons.clear, Icons.error];
  final screen = find.descendant(
    of: find.byType(MindScreen),
    matching: find.byWidgetPredicate((_) => true),
  );
  for (final w in tester.widgetList(screen)) {
    if (w is Icon) {
      expect(crosses.contains(w.icon), isFalse);
      expect(w.color, isNot(AppColors.alert), reason: '$w');
    }
    if (w is Text) expect(w.style?.color, isNot(AppColors.alert));
    if (w is Material) expect(w.color, isNot(AppColors.alert));
  }
}

/// Plays today's whole session in English: money right, wrong, right
/// (2 of 3); 3 of 4 list items plus one that was not on the list; all pairs
/// after one mismatch; the day wrong; the date right.
Future<void> _playAll(WidgetTester tester) async {
  await _tap(tester, 'mind-start');
  for (final i in _day.shoppingList) {
    expect(find.byKey(Key('remember-${i.en}')), findsOneWidget);
  }
  await _tap(tester, 'mind-remembered');

  for (final (n, q) in _day.money.indexed) {
    final right = q.options.indexOf(q.answer);
    final pick = n == 1 ? (right + 1) % 3 : right;
    await _tap(tester, 'choice-money-$n-$pick');
    final line = tester.widget<Text>(find.byKey(Key('mind-line-money-$n')));
    expect(line.data, n == 1 ? 'The answer: ${q.answer} pounds' : 'Well done!');
    _expectNoRed(tester);
    await _tap(tester, 'mind-next-money-$n');
  }

  final list = _day.shoppingList;
  final other = _day.shoppingGrid.firstWhere((i) => !list.contains(i));
  for (final i in [...list.take(3), other]) {
    await _tap(tester, 'recall-${i.en}');
  }
  await _tap(tester, 'mind-recall-done');
  expect(find.byKey(const Key('mind-recall-list')), findsOneWidget);
  _expectNoRed(tester);
  await _tap(tester, 'mind-next-recall');

  // Pairs: one mismatch first, then every pair.
  final faces = _day.pairs;
  final mismatch = faces.indexWhere((f) => f != faces[0]);
  await _tap(tester, 'pair-0');
  await _tap(tester, 'pair-$mismatch');
  _expectNoRed(tester);
  for (final face in faces.toSet()) {
    for (final (i, f) in faces.indexed) {
      if (f == face) await _tap(tester, 'pair-$i');
    }
  }
  expect(find.byKey(const Key('mind-pairs-done')), findsOneWidget);
  await _tap(tester, 'mind-next-pairs');

  final c = _day.calendar;
  final right = c.dayOptions.indexOf(c.today);
  await _tap(tester, 'choice-calendar-day-${(right + 1) % 3}');
  expect(
    tester.widget<Text>(find.byKey(const Key('mind-line-calendar-day'))).data,
    startsWith('The answer: '),
  );
  await _tap(tester, 'mind-next-calendar-day');
  await _tap(tester, 'choice-calendar-date-${c.dateOptions.indexOf(c.today)}');
  expect(
    tester.widget<Text>(find.byKey(const Key('mind-line-calendar-date'))).data,
    'Today is Wednesday, December 30.',
  );
  await _tap(tester, 'mind-next-calendar-date');
}

void main() {
  test('the day is the same all day and the content is our own', () {
    final again = MindDay.forDate(DateTime(2026, 12, 30, 23, 59));
    expect(again.shoppingList, _day.shoppingList);
    expect(again.pairs, _day.pairs);
    expect(_day.shoppingList, hasLength(shoppingListSize));
    expect(_day.shoppingGrid, hasLength(shoppingChoices));
    expect(_day.shoppingGrid.toSet().containsAll(_day.shoppingList), isTrue);
    expect(_day.pairs, hasLength(pairsCount * 2));
    for (final q in _day.money) {
      expect(q.options, hasLength(3));
      expect(q.options.toSet(), hasLength(3));
      expect(q.options, contains(q.answer));
      expect(q.answer, greaterThan(0));
    }
    // None of the well-known screening word lists (we never copy them).
    const screeningWords = {
      'face',
      'velvet',
      'church',
      'daisy',
      'red',
      'apple',
      'table',
      'penny',
    }; // fmt: skip
    for (final i in marketItems) {
      expect(screeningWords.contains(i.en.toLowerCase()), isFalse);
    }
  });

  testWidgets('the whole session: each game saved once, counts only for '
      'the shopping list and money, and the same encouragement at the end', (
    tester,
  ) async {
    final saved = <Map<String, dynamic>>[];
    await _start(tester, _backend(saved: saved), openGames: true);
    await _playAll(tester);

    expect(
      find.text("That's today's games done. Well done! See you tomorrow."),
      findsOneWidget,
    );
    _expectNoRed(tester);
    expect(saved, [
      {'game': 'money', 'correct': 2},
      {'game': 'shopping_list', 'correct': 3},
      {'game': 'pairs'},
      {'game': 'calendar'},
    ]);
    // No number or percentage of the patient's own results anywhere.
    for (final w in tester.allWidgets.whereType<Text>()) {
      expect(w.data ?? '', isNot(contains('%')));
    }
  });

  testWidgets('games already done today are left out', (tester) async {
    final saved = <Map<String, dynamic>>[];
    await _start(
      tester,
      _backend(done: ['shopping_list', 'money', 'pairs'], saved: saved),
      openGames: true,
    );
    await _tap(tester, 'mind-start');
    expect(find.byKey(const Key('mind-title-calendar-day')), findsOneWidget);
  });

  testWidgets('Home card: shown until done; "Not today" hides it until '
      'tomorrow, without asking again', (tester) async {
    final store = MemoryAssistantSettingsStore(
      const AssistantSettings(largerTextAsked: true),
    );
    await _start(tester, _backend(), store: store);
    await scrollTo(tester, find.byKey(const Key('mind-card')));
    expect(find.text('Fancy a little game today?'), findsOneWidget);
    await _tap(tester, 'mind-not-today');
    expect(find.byKey(const Key('mind-card')), findsNothing);
    expect(store.settings.mindSkippedDay, '2026-12-30');
  });

  testWidgets('Home card: hidden when every game is done today', (
    tester,
  ) async {
    await _start(
      tester,
      _backend(done: ['shopping_list', 'pairs', 'money', 'calendar']),
    );
    expect(find.byKey(const Key('mind-card')), findsNothing);
  });

  testWidgets('Settings: on by default; turned off, the card goes away', (
    tester,
  ) async {
    final store = MemoryAssistantSettingsStore(
      const AssistantSettings(largerTextAsked: true),
    );
    await _start(tester, _backend(), store: store);
    await pushRoute(tester, '/profile/assistant');
    final toggle = find.byKey(const Key('mind-games'));
    expect(tester.widget<SwitchListTile>(toggle).value, isTrue);
    await scrollTo(tester, toggle);
    await tester.tap(toggle);
    await tester.pumpAndSettle();
    expect(store.settings.mindGames, isFalse);
    Navigator.of(tester.element(toggle)).pop();
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('mind-card')), findsNothing);
  });

  testWidgets('Egyptian Arabic follows the profile gender: feminine for a '
      'woman', (tester) async {
    await _start(tester, _backend(gender: 'female'), language: 'ar');
    await scrollTo(tester, find.byKey(const Key('mind-card')));
    expect(find.text('تلعبي شوية النهارده؟'), findsOneWidget);
    expect(find.text('مش النهارده'), findsOneWidget);
  });

  testWidgets('Egyptian Arabic: masculine when the gender is empty', (
    tester,
  ) async {
    await _start(tester, _backend(gender: null), language: 'ar');
    await scrollTo(tester, find.byKey(const Key('mind-card')));
    expect(find.text('تلعب شوية النهارده؟'), findsOneWidget);
  });

  testWidgets('Read aloud: the list is read with the Arabic voice', (
    tester,
  ) async {
    final speech = FakeSpeech();
    await _start(
      tester,
      _backend(),
      language: 'ar',
      speech: speech,
      openGames: true,
    );
    await _tap(tester, 'mind-start');
    await _tap(tester, 'read-aloud-mind-remember');
    expect(speech.spoken.map((s) => s.language), everyElement('ar'));
    expect(
      speech.spoken.first.text,
      'افتكري الحاجات دي، هنسألك عليها بعد شوية.',
    );
    expect(speech.spoken.last.text, contains(_day.shoppingList.first.ar));
  });

  for (final language in ['en', 'ar']) {
    testWidgets('2x text with elderly mode, $language: every step fits', (
      tester,
    ) async {
      await _start(
        tester,
        _backend(),
        language: language,
        textScale: 2.0,
        store: MemoryAssistantSettingsStore(
          const AssistantSettings(largerTextAsked: true, elderlyMode: true),
        ),
      );
      await scrollTo(tester, find.byKey(const Key('mind-card')));
      expect(tester.takeException(), isNull);
      await _tap(tester, 'mind-play');
      if (language == 'en') {
        await _playAll(tester);
      } else {
        // The same path in Arabic, checked for layout only.
        await _tap(tester, 'mind-start');
        await _tap(tester, 'mind-remembered');
        for (var n = 0; n < _day.money.length; n++) {
          await _tap(tester, 'choice-money-$n-0');
          await _tap(tester, 'mind-next-money-$n');
        }
        await _tap(tester, 'recall-${_day.shoppingGrid.first.en}');
        await _tap(tester, 'mind-recall-done');
        await _tap(tester, 'mind-next-recall');
        for (final face in _day.pairs.toSet()) {
          for (final (i, f) in _day.pairs.indexed) {
            if (f == face) await _tap(tester, 'pair-$i');
          }
        }
        await _tap(tester, 'mind-next-pairs');
        await _tap(tester, 'choice-calendar-day-0');
        await _tap(tester, 'mind-next-calendar-day');
        await _tap(tester, 'choice-calendar-date-0');
        await _tap(tester, 'mind-next-calendar-date');
      }
      expect(find.byKey(const Key('mind-title-end')), findsOneWidget);
      await _tap(tester, 'mind-home');
    });
  }

  test(
    'wording guard: no patient-facing game text blames, scores or tests',
    () {
      const banned = [
        // Arabic
        'غلط', 'خطأ', 'خاطئ', 'ضعيف', 'فشل', 'درجة', 'نتيجة', 'نتيجت', 'ذاكرتك',
        'خرف', 'اختبار', 'امتحان', 'سيئ', 'وحش',
        // English
        'wrong', 'incorrect', 'bad', 'poor', 'fail', 'score', 'result',
        'dementia', 'test', 'mistake', 'weak',
      ]; // fmt: skip
      for (final language in ['en', 'ar']) {
        final arb = jsonDecode(
          File('lib/l10n/app_$language.arb').readAsStringSync(),
        ) as Map<String, dynamic>;
        final mind = {
          for (final e in arb.entries)
            if (e.key.startsWith('mind')) e.key: e.value as String,
        };
        expect(mind, isNotEmpty);
        for (final MapEntry(:key, :value) in mind.entries) {
          for (final word in banned) {
            expect(
              value.toLowerCase().contains(word),
              isFalse,
              reason: '$language $key contains "$word"',
            );
          }
        }
      }
    },
  );

  test('the doctor note is there in both languages, word for word', () {
    for (final (language, words) in [
      ('en', 'not a dementia test and not a diagnosis'),
      ('ar', 'ليس اختبارًا للخرف وليس تشخيصًا'),
    ]) {
      final arb = jsonDecode(
        File('lib/l10n/app_$language.arb').readAsStringSync(),
      ) as Map<String, dynamic>;
      expect(arb['progressMindNote'] as String, contains(words));
    }
  });
}
