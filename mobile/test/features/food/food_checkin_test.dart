import 'dart:convert';

import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/features/food/food_checkin_screens.dart';
import 'package:eldercare/features/home/home_screen.dart';
import 'package:eldercare/features/progress/progress_repository.dart';
import 'package:eldercare/features/progress/progress_screen.dart';
import 'package:eldercare/l10n/app_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';
import '../../support/medications_fixtures.dart' show patientProfileJson;

/// Food check-in (M11, ADR-037): the patient sees only "Saved, thank you" and,
/// for a Major only, one calm line; the doctor sees a plain diary and,
/// separately, the DDInter-backed known interactions. Synthetic data only.

const _chips = [
  {
    'key': 'grapefruit',
    'kind': 'checked',
    'label_en': 'Grapefruit or its juice',
    'label_ar': 'جريب فروت أو عصيره',
    'examples_en': '',
    'examples_ar': '',
  },
  {
    'key': 'leafy_greens',
    'kind': 'checked',
    'label_en': 'Green leafy vegetables',
    'label_ar': 'خضار ورقي أخضر',
    'examples_en': 'Molokhia, spinach, rocket, lettuce, vine leaves',
    'examples_ar': 'ملوخية، سبانخ، جرجير، خس، ورق عنب',
  },
  {
    'key': 'tea',
    'kind': 'diary',
    'label_en': 'Tea',
    'label_ar': 'شاي',
    'examples_en': '',
    'examples_ar': '',
  },
  {
    'key': 'other',
    'kind': 'other',
    'label_en': 'Something else',
    'label_ar': 'حاجة تانية',
    'examples_en': '',
    'examples_ar': '',
  },
];

Map<String, dynamic> _checkin(List<String> keys, {bool none = false}) => {
  'date': '2026-12-29',
  'chip_keys': keys,
  'none_of_these': none,
  'other_text': null,
  'answered_at': '2026-12-29T10:00:00Z',
};

FakeBackend _patientBackend({
  List<String> notice = const [],
  bool alcoholAsked = true,
  Map<String, dynamic>? today,
  bool alcoholNotice = false,
}) => FakeBackend()
  ..on('GET', '/profiles/me', (_) => FakeResponse.error(404, 'x'))
  ..on('GET', '/invitations', (_) => const FakeResponse(200, {'items': []}))
  ..on('GET', '/food/chips', (_) => const FakeResponse(200, {'chips': _chips}))
  ..on(
    'GET',
    '/me/food-checkin',
    (_) => FakeResponse(200, {
      'date': '2026-12-29',
      'checkin': today,
      'alcohol_asked': alcoholAsked,
    }),
  )
  ..on('PUT', '/me/food-checkin', (r) {
    final body = r.data as Map<String, dynamic>;
    return FakeResponse(200, {
      'checkin': {
        ..._checkin([for (final k in body['chip_keys'] as List) k as String]),
        'none_of_these': body['none_of_these'],
        'other_text': body['other_text'],
      },
      'notice_chip_keys': notice,
    });
  })
  ..on(
    'GET',
    '/me/food-settings',
    (_) => const FakeResponse(200, {'alcohol': null, 'answered_at': null}),
  )
  ..on('PUT', '/me/food-settings', (r) {
    final body = r.data as Map<String, dynamic>;
    return FakeResponse(200, {
      'alcohol': body['alcohol'],
      'answered_at': '2026-12-29T10:00:00Z',
      'notice': alcoholNotice,
    });
  });

Future<void> _openCheckin(
  WidgetTester tester,
  FakeBackend backend, {
  String language = 'en',
}) async {
  await pumpApp(
    tester,
    backend: backend,
    storage: MemoryTokenStorage(session('a', 'r')),
  );
  if (language != 'en') await setLanguage(tester, language);
  await pushRoute(tester, '/patient/food');
}

Future<void> _tapChip(WidgetTester tester, String key) async {
  await scrollTo(tester, find.byKey(Key(key)));
  await tester.tap(find.byKey(Key(key)));
  await tester.pumpAndSettle();
}

Future<void> _save(WidgetTester tester) async {
  await scrollTo(tester, find.byKey(const Key('food-save')));
  await tester.tap(find.byKey(const Key('food-save')));
  await tester.pumpAndSettle();
}

Map<String, dynamic> _sent(FakeBackend backend, String path) =>
    backend.calls(path).where((r) => r.method == 'PUT').last.data
        as Map<String, dynamic>;

/// Words the patient's food screens must never show (FR-077, BR-018).
final _forbidden = RegExp(
  r'interaction|safe|avoid|stop|major|moderate|minor|severity|level|ddinter|'
  r'تفاعل|آمن|تجنب|بطّل|بطل|توقف|امتنع|خطير|شديد|متوسط',
  caseSensitive: false,
);

void main() {
  testWidgets('Home asks once a day and opens the check-in', (tester) async {
    await pumpApp(
      tester,
      backend: _patientBackend(),
      storage: MemoryTokenStorage(session('a', 'r')),
    );
    await scrollTo(tester, find.byKey(const Key('food-checkin-card')));
    expect(find.text('What did you eat today?'), findsOneWidget);
    await tester.tap(find.byKey(const Key('food-checkin-open')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('food-chip-grapefruit')), findsOneWidget);
    expect(
      find.text('Molokhia, spinach, rocket, lettuce, vine leaves'),
      findsOneWidget,
    );
  });

  testWidgets('Home shows today\'s answer with "Change"', (tester) async {
    await pumpApp(
      tester,
      backend: _patientBackend(today: _checkin(['tea', 'leafy_greens'])),
      storage: MemoryTokenStorage(session('a', 'r')),
    );
    await scrollTo(tester, find.byKey(const Key('food-checkin-card')));
    expect(find.text('Today: Tea, Green leafy vegetables'), findsOneWidget);
    expect(find.text('Change'), findsOneWidget);
  });

  testWidgets('Home shows nothing about food when the server cannot answer', (
    tester,
  ) async {
    await pumpApp(
      tester,
      backend: FakeBackend()
        ..on('GET', '/profiles/me', (_) => FakeResponse.error(404, 'x')),
      storage: MemoryTokenStorage(session('a', 'r')),
    );
    expect(find.byKey(const Key('food-checkin-card')), findsNothing);
  });

  testWidgets('a Major gives the calm line, and nothing about the medicine', (
    tester,
  ) async {
    final backend = _patientBackend(notice: ['grapefruit']);
    await _openCheckin(tester, backend);
    await _tapChip(tester, 'food-chip-grapefruit');
    await _tapChip(tester, 'food-chip-tea');
    await _save(tester);

    expect(_sent(backend, '/me/food-checkin'), {
      'chip_keys': ['grapefruit', 'tea'],
      'none_of_these': false,
    });
    expect(find.text('Saved, thank you.'), findsOneWidget);
    expect(
      find.text(
        'Grapefruit or its juice: this food may affect one of your '
        'medicines. Ask your doctor.',
      ),
      findsOneWidget,
    );
    expect(find.byKey(const Key('food-calm-tea')), findsNothing);
  });

  for (final (name, keys) in [
    ('a Moderate (vitamin K)', ['leafy_greens']),
    ('a diary food', ['tea']),
  ]) {
    testWidgets('$name gives only "Saved, thank you"', (tester) async {
      await _openCheckin(tester, _patientBackend());
      for (final k in keys) {
        await _tapChip(tester, 'food-chip-$k');
      }
      await _save(tester);
      expect(find.text('Saved, thank you.'), findsOneWidget);
      expect(find.byType(CalmLine), findsNothing);
      for (final text in tester.widgetList<Text>(find.byType(Text))) {
        expect(text.data ?? '', isNot(matches(_forbidden)));
      }
    });
  }

  testWidgets('there is no "None of these" tile: saving with nothing ticked '
      'means none of the listed foods', (tester) async {
    final backend = _patientBackend();
    await _openCheckin(tester, backend);
    expect(find.byKey(const Key('food-none')), findsNothing);
    expect(find.text('None of these'), findsNothing);
    expect(
      find.text('If you had none of these, just tap Save.'),
      findsOneWidget,
    );
    await _save(tester);
    expect(_sent(backend, '/me/food-checkin'), {
      'chip_keys': <String>[],
      'none_of_these': true,
    });
    expect(find.byType(CalmLine), findsNothing);
  });

  testWidgets('unticking every food and saving also means none of them', (
    tester,
  ) async {
    final backend = _patientBackend();
    await _openCheckin(tester, backend);
    await _tapChip(tester, 'food-chip-tea');
    await _tapChip(tester, 'food-chip-tea');
    await _save(tester);
    expect(_sent(backend, '/me/food-checkin'), {
      'chip_keys': <String>[],
      'none_of_these': true,
    });
  });

  testWidgets('"Ate something else?" is always there; text alone saves '
      '"Something else"', (tester) async {
    final backend = _patientBackend();
    await _openCheckin(tester, backend);
    expect(find.byKey(const Key('food-chip-other')), findsNothing);
    expect(find.text('Ate something else? (optional)'), findsOneWidget);
    await tester.enterText(find.byKey(const Key('food-other-text')), 'Koshari');
    await _save(tester);
    expect(_sent(backend, '/me/food-checkin'), {
      'chip_keys': ['other'],
      'none_of_these': false,
      'other_text': 'Koshari',
    });
  });

  testWidgets('text with ticked foods keeps the list order', (tester) async {
    final backend = _patientBackend();
    await _openCheckin(tester, backend);
    await _tapChip(tester, 'food-chip-tea');
    await tester.enterText(
      find.byKey(const Key('food-other-text')),
      '  Koshari  ',
    );
    await _tapChip(tester, 'food-chip-grapefruit');
    await _save(tester);
    expect(_sent(backend, '/me/food-checkin'), {
      'chip_keys': ['grapefruit', 'tea', 'other'],
      'none_of_these': false,
      'other_text': 'Koshari',
    });
  });

  testWidgets('spaces only in the text field do not count as an answer', (
    tester,
  ) async {
    final backend = _patientBackend();
    await _openCheckin(tester, backend);
    await tester.enterText(find.byKey(const Key('food-other-text')), '   ');
    await _save(tester);
    expect(_sent(backend, '/me/food-checkin'), {
      'chip_keys': <String>[],
      'none_of_these': true,
    });
  });

  testWidgets('an earlier "Something else" without text is kept on saving '
      'again', (tester) async {
    final backend = _patientBackend(today: _checkin(['tea', 'other']));
    await _openCheckin(tester, backend);
    await _save(tester);
    expect(_sent(backend, '/me/food-checkin'), {
      'chip_keys': ['tea', 'other'],
      'none_of_these': false,
    });
  });

  testWidgets('a "nothing from the list" answer shows as such on Home', (
    tester,
  ) async {
    await pumpApp(
      tester,
      backend: _patientBackend(today: _checkin(const [], none: true)),
      storage: MemoryTokenStorage(session('a', 'r')),
    );
    await scrollTo(tester, find.byKey(const Key('food-checkin-card')));
    expect(find.textContaining('Nothing from the list'), findsOneWidget);
  });

  testWidgets('the one-time alcohol question follows the first answer and can '
      'be skipped', (tester) async {
    final backend = _patientBackend(alcoholAsked: false);
    await _openCheckin(tester, backend);
    await _tapChip(tester, 'food-chip-tea');
    await _save(tester);
    expect(find.text('One more question (optional)'), findsOneWidget);
    await scrollTo(tester, find.byKey(const Key('food-alcohol-prefer_not')));
    await tester.tap(find.byKey(const Key('food-alcohol-prefer_not')));
    await tester.pumpAndSettle();
    expect(_sent(backend, '/me/food-settings'), {'alcohol': 'prefer_not'});
    expect(find.byKey(const Key('food-alcohol-saved')), findsOneWidget);
    expect(find.byKey(const Key('food-calm-alcohol')), findsNothing);
  });

  testWidgets('once answered, the alcohol question is not asked again', (
    tester,
  ) async {
    await _openCheckin(tester, _patientBackend());
    await _tapChip(tester, 'food-chip-tea');
    await _save(tester);
    expect(find.byKey(const Key('food-alcohol-once')), findsNothing);
  });

  testWidgets('alcohol "yes" with a Major gives the unnamed calm line', (
    tester,
  ) async {
    final backend = _patientBackend(alcoholNotice: true);
    await _openCheckin(tester, backend);
    await tester.tap(find.byKey(const Key('food-settings-open')));
    await tester.pumpAndSettle();
    expect(
      find.text('Do you sometimes have drinks that contain alcohol?'),
      findsOneWidget,
    );
    await tester.tap(find.byKey(const Key('food-alcohol-yes')));
    await tester.pumpAndSettle();
    expect(_sent(backend, '/me/food-settings'), {'alcohol': 'yes'});
    expect(
      find.text('This may affect one of your medicines. Ask your doctor.'),
      findsOneWidget,
    );
  });

  testWidgets('Arabic: Egyptian wording, the calm line in Arabic, RTL', (
    tester,
  ) async {
    await _openCheckin(
      tester,
      _patientBackend(notice: ['grapefruit']),
      language: 'ar',
    );
    expect(find.text('كلت إيه النهارده؟'), findsOneWidget);
    expect(find.text('جريب فروت أو عصيره'), findsOneWidget);
    expect(
      directionOf(tester, find.text('جريب فروت أو عصيره')),
      TextDirection.rtl,
    );
    await _tapChip(tester, 'food-chip-grapefruit');
    await _save(tester);
    expect(find.text('اتسجل، شكراً.'), findsOneWidget);
    expect(
      find.text(
        'جريب فروت أو عصيره: الأكل ده ممكن يأثر على دوا من أدويتك. اسأل دكتورك.',
      ),
      findsOneWidget,
    );
  });

  testWidgets('Arabic for a woman: «كلتي» and «اسألي دكتورك»', (tester) async {
    await _openCheckin(
      tester,
      _patientBackend(notice: ['grapefruit'])..on(
        'GET',
        '/profiles/me',
        (_) => FakeResponse(200, {...patientProfileJson(), 'gender': 'female'}),
      ),
      language: 'ar',
    );
    expect(find.text('كلتي إيه النهارده؟'), findsOneWidget);
    await _tapChip(tester, 'food-chip-grapefruit');
    await _save(tester);
    expect(
      find.text(
        'جريب فروت أو عصيره: الأكل ده ممكن يأثر على دوا من أدويتك. اسألي دكتورك.',
      ),
      findsOneWidget,
    );
  });

  test('no patient-side food string, in either language, names a level, '
      '"interaction", "safe", or tells the patient to avoid or stop', () {
    // Both gendered forms of every gendered line are checked.
    for (final (code, gender) in [
      ('en', 'male'),
      ('ar', 'male'),
      ('ar', 'female'),
    ]) {
      final l = lookupAppLocalizations(Locale(code));
      final strings = <String>[
        l.foodCheckinTitle(gender),
        l.foodCheckinHint(gender),
        l.foodCheckinOpen,
        l.foodCheckinChange,
        l.foodTodayAnswered('x'),
        l.foodNothingFromList,
        l.foodOtherAsk(gender),
        l.foodNoneHint(gender),
        l.foodSave(gender),
        l.foodSaved,
        l.foodCalmLine('x', gender),
        l.foodCalmLineGeneral(gender),
        l.foodDone,
        l.foodSettingsTitle,
        l.foodOneMoreQuestion,
        l.foodAlcoholQuestion(gender),
        l.foodAlcoholOptional,
        l.foodAlcoholYes,
        l.foodAlcoholNo,
        l.foodAlcoholPreferNot,
        l.foodAnswerSaved,
      ];
      for (final s in strings) {
        expect(s, isNot(matches(_forbidden)), reason: '$code $gender: $s');
      }
    }
    // The chip labels and examples the app shows come from the server's file;
    // the fixture mirrors it.
    expect(jsonEncode(_chips), isNot(matches(_forbidden)));
  });

  for (final language in ['en', 'ar']) {
    testWidgets('large text (1.5x) has no overflow, $language', (tester) async {
      await pumpApp(
        tester,
        backend: _patientBackend(notice: ['grapefruit'], alcoholAsked: false),
        storage: MemoryTokenStorage(session('a', 'r')),
        textScale: 1.5,
      );
      if (language != 'en') await setLanguage(tester, language);
      await pushRoute(tester, '/patient/food');
      expect(tester.takeException(), isNull);
      await _tapChip(tester, 'food-chip-grapefruit');
      await _save(tester);
      expect(tester.takeException(), isNull);
      expect(find.byType(CalmLine), findsOneWidget);
    });
  }

  testWidgets('patient screens meet the tap-target guidelines', (tester) async {
    await _openCheckin(tester, _patientBackend());
    await expectAccessibleTapTargets(tester);
  });

  // --- the doctor ---------------------------------------------------------

  group('doctor, Patient progress', () {
    Map<String, dynamic> progress({bool medications = true}) => {
      'patient_id': 'p1',
      'timezone': 'Africa/Cairo',
      'shared': {'medications': medications, 'rehabilitation': false},
      'adherence': medications ? <Map<String, dynamic>>[] : null,
      'pain': null,
      'events': <Map<String, dynamic>>[],
    };

    Map<String, dynamic> day(
      String date, {
      List<Map<String, dynamic>>? items,
    }) => items == null
        ? {'date': date, 'status': 'not_recorded'}
        : {
            'date': date,
            'status': 'answered',
            'none_of_these': false,
            'items': items,
          };

    Map<String, dynamic> item(String key, String en, {String? text}) => {
      'key': key,
      'label_en': en,
      'label_ar': en,
      'other_text': text,
    };

    Map<String, dynamic> log({bool withInteraction = true}) => {
      'patient_id': 'p1',
      'timezone': 'Africa/Cairo',
      'start': '2026-12-23',
      'end': '2026-12-29',
      'alcohol': 'prefer_not',
      'alcohol_answered_at': '2026-12-20T10:00:00Z',
      'diary': [
        day(
          '2026-12-29',
          items: [
            item('leafy_greens', 'Green leafy vegetables'),
            item('tea', 'Tea'),
            item('other', 'Something else', text: 'Koshari'),
          ],
        ),
        day('2026-12-28'),
      ],
      'interactions': [
        if (withInteraction)
          {
            'food_key': 'leafy_greens',
            'food_label_en': 'Green leafy vegetables',
            'food_label_ar': 'خضار ورقي أخضر',
            'from_settings': false,
            'ddinter_food_item': 'food high in vitamin K',
            'medicine': {
              'kind': 'doctor_medication',
              'id': 'm1',
              'name': 'Synthetic Coag',
              'verification': null,
            },
            'ingredient': 'Betacoag',
            'severity': 'moderate',
            'source_severity_raw': 'Moderate',
            'mechanism': 'Antagonism',
            'management': 'Keep vitamin K intake steady.',
            'source': 'DDInter',
            'source_version': 'DDInter 2.0 pages, synthetic',
            'dates': ['2026-12-29'],
          },
      ],
      'medicines_without_food_data': [
        {
          'kind': 'personal_reminder',
          'id': 'r1',
          'name': 'Herbal mix',
          'verification': 'patient_reported_unverified',
        },
      ],
    };

    Future<FakeBackend> open(
      WidgetTester tester, {
      bool medications = true,
      bool withInteraction = true,
    }) async {
      final backend = FakeBackend()
        ..on('GET', '/profiles/me', (_) => FakeResponse.error(404, 'x'))
        ..on(
          'GET',
          '/patients/p1/progress',
          (_) => FakeResponse(200, progress(medications: medications)),
        )
        ..on(
          'GET',
          '/patients/p1/food-log',
          (_) => FakeResponse(200, log(withInteraction: withInteraction)),
        );
      await pumpApp(
        tester,
        backend: backend,
        storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
      );
      Navigator.of(tester.element(find.byType(HomeScreen))).push(
        MaterialPageRoute<void>(
          builder: (_) => const PatientProgressScreen(
            source: PatientSource('p1'),
            patientName: 'Sara Ali',
          ),
        ),
      );
      await tester.pumpAndSettle();
      return backend;
    }

    testWidgets('the diary lists every food plainly, with Not recorded days', (
      tester,
    ) async {
      await open(tester);
      await scrollTo(tester, find.byKey(const Key('food-diary')));
      expect(
        find.text(
          'Green leafy vegetables, Tea, Something else: '
          '\u2068Koshari\u2069',
        ),
        findsOneWidget,
      );
      expect(find.text('Not recorded'), findsOneWidget);
      expect(
        find.text('Alcohol (one-time question): Prefer not to say'),
        findsOneWidget,
      );
    });

    testWidgets('known interactions show the DDInter row with its level, '
        'text and source', (tester) async {
      await open(tester);
      await scrollTo(tester, find.byKey(const Key('food-interaction-0')));
      expect(
        find.text('Green leafy vegetables with \u2068Synthetic Coag\u2069'),
        findsOneWidget,
      );
      expect(find.text('Severity: Moderate'), findsOneWidget);
      await tester.tap(find.byKey(const Key('food-interaction-0')));
      await tester.pumpAndSettle();
      expect(find.text('Keep vitamin K intake steady.'), findsOneWidget);
      expect(
        find.text('Source: DDInter (\u2066DDInter 2.0 pages, synthetic\u2069)'),
        findsOneWidget,
      );
      await scrollTo(tester, find.byKey(const Key('food-not-checked')));
      expect(
        find.text('Not checked for food: \u2068Herbal mix\u2069'),
        findsOneWidget,
      );
      expect(find.byKey(const Key('food-known-note')), findsOneWidget);
    });

    testWidgets('no known interaction: says what DDInter has, never "safe"', (
      tester,
    ) async {
      await open(tester, withInteraction: false);
      await scrollTo(tester, find.byKey(const Key('food-known-empty')));
      final empty = tester.widget<Text>(
        find.byKey(const Key('food-known-empty')),
      );
      expect(empty.data, isNot(contains('safe')));
      expect(find.byKey(const Key('food-known-note')), findsOneWidget);
    });

    testWidgets('without the medications scope the food log is not shared '
        'and not loaded', (tester) async {
      final backend = await open(tester, medications: false);
      await scrollTo(tester, find.byKey(const Key('food-diary')));
      expect(backend.calls('/patients/p1/food-log'), isEmpty);
      expect(find.byKey(const Key('food-interaction-0')), findsNothing);
    });
  });
}
