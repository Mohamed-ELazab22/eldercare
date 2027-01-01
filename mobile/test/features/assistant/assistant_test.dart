import 'dart:async';

import 'package:eldercare/app.dart';
import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/core/time/clock.dart';
import 'package:eldercare/features/assistant/assistant_settings.dart';
import 'package:eldercare/features/assistant/speech.dart';
import 'package:eldercare/features/notifications/notifications_repository.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';
import '../../support/medications_fixtures.dart';

/// Friday 18 December 2026, 11:00 in Cairo (09:00 UTC).
final _now = DateTime.utc(2026, 12, 18, 9);

class AssistantBackend {
  AssistantBackend({String language = 'en', String? gender = 'female'}) {
    backend
      ..on(
        'GET',
        '/profiles/me',
        (_) => FakeResponse(200, {
          ...patientProfileJson(),
          'preferred_language': language,
          'gender': gender,
        }),
      )
      ..on(
        'GET',
        '/me/occurrences',
        (_) => FakeResponse(200, occurrenceListJson(occurrences)),
      )
      ..on(
        'GET',
        '/me/exercise-occurrences',
        (_) => FakeResponse(200, {
          'items': exercises,
          'timezone': 'Africa/Cairo',
          'server_time': _now.toIso8601String(),
        }),
      )
      ..on(
        'GET',
        '/notifications/unread-count',
        (_) => FakeResponse(200, {
          'unread_count': notifications
              .where((n) => n['is_read'] == false)
              .length,
        }),
      )
      ..on(
        'GET',
        '/notifications',
        (_) => FakeResponse(200, {
          'items': notifications,
          'unread_count': notifications
              .where((n) => n['is_read'] == false)
              .length,
        }),
      );
  }

  final backend = FakeBackend();
  final occurrences = <Map<String, dynamic>>[];
  final exercises = <Map<String, dynamic>>[];
  final notifications = <Map<String, dynamic>>[];
}

Map<String, dynamic> exerciseJson(
  DateTime at, {
  String name = 'Sit to stand',
}) => {
  'exercise_id': 'e1',
  'referral_id': 'ref1',
  'scheduled_at': at.toIso8601String(),
  'name': name,
  'status': 'due',
  'opens_at': at.subtract(const Duration(hours: 1)).toIso8601String(),
  'closes_at': at.add(const Duration(hours: 2)).toIso8601String(),
};

Map<String, dynamic> notificationJson(String type, {bool read = false}) => {
  'id': 'n-$type',
  'type': type,
  'actor_name': 'Dr. Mona Adel',
  'reference_type': 'instruction',
  'reference_id': 'i1',
  'is_read': read,
  'created_at': '2026-12-18T08:00:00Z',
};

Future<FakeSpeech> openHome(
  WidgetTester tester,
  AssistantBackend data, {
  AssistantSettings settings = const AssistantSettings(),
  FakeSpeech? speech,
  UserRole role = UserRole.patient,
  String language = 'en',
  bool introduced = true,
  MemoryAssistantSettingsStore? store,
}) async {
  final fake = speech ?? FakeSpeech();
  await pumpApp(
    tester,
    backend: data.backend,
    storage: MemoryTokenStorage(session('a', 'r', role: role)),
    assistantStore:
        store ??
        MemoryAssistantSettingsStore(
          settings.copyWith(largerTextAsked: true, noorIntroduced: introduced),
        ),
    languageStore: MemoryLanguageStore(language),
    speech: fake,
    overrides: [clockProvider.overrideWithValue(() => _now)],
  );
  return fake;
}

String bubbleText(WidgetTester tester) =>
    tester.widget<Text>(find.byKey(const Key('assistant-text'))).data!;

Future<void> tapNoor(WidgetTester tester) async {
  // Her picture, at the top of the bubble: a tall bubble (large text) may
  // reach under the bottom bar. No scrolling: scrolled to the very top she
  // would sit under the transparent app bar.
  await tester.tap(find.byKey(const Key('assistant-avatar')));
  await tester.pumpAndSettle();
}

List<String> said(FakeSpeech speech) => [for (final s in speech.spoken) s.text];

void main() {
  test('the language of a text: Arabic letters mean Arabic', () {
    expect(languageOfText('Walk 20 minutes'), 'en');
    expect(languageOfText('امشِ ٢٠ دقيقة'), 'ar');
    expect(languageOfText('Panadol مرتين'), 'ar');
  });

  testWidgets('she never speaks on her own: a tap hint under her, even with '
      'a dose due', (tester) async {
    final data = AssistantBackend()
      ..occurrences.add(
        occurrenceJson(at: _now.subtract(const Duration(minutes: 5))),
      )
      ..notifications.add(notificationJson('instruction_delivered'));
    final speech = await openHome(tester, data);
    // A few minutes pass on Home: still silent.
    await tester.pump(const Duration(minutes: 3));
    await tester.pumpAndSettle();

    expect(speech.spoken, isEmpty);
    expect(
      bubbleText(tester),
      "Tap here and I'll tell you what you have today",
    );
  });

  testWidgets('a tap says the one thing of today; no "more" line', (
    tester,
  ) async {
    final data = AssistantBackend()
      ..occurrences.add(
        occurrenceJson(at: _now.subtract(const Duration(minutes: 5))),
      );
    final speech = await openHome(tester, data);

    await tapNoor(tester);

    expect(said(speech), ["It's time for your medicine."]);
    expect(speech.spoken.single.language, 'en');
    expect(bubbleText(tester), "It's time for your medicine.");
    expect(said(speech).join(), isNot(contains('Amlodipine')));
    expect(find.byKey(const Key('assistant-more')), findsNothing);
  });

  testWidgets('several things: most important first, "And X more things", '
      'each tap the next one, then from the start', (tester) async {
    final data = AssistantBackend()
      ..occurrences.addAll([
        occurrenceJson(at: _now.subtract(const Duration(minutes: 5))),
        occurrenceJson(
          sourceId: 'm2',
          at: _now.subtract(const Duration(hours: 3)),
        ),
      ])
      ..notifications.add(notificationJson('instruction_delivered'))
      ..exercises.add(exerciseJson(_now.add(const Duration(hours: 2))));
    final speech = await openHome(tester, data);

    const order = [
      'A dose is past its time. Ask your doctor before taking it.',
      "It's time for your medicine.",
      'Your doctor has sent you new instructions.',
      'You have exercises later today.',
    ];
    for (final (i, sentence) in order.indexed) {
      await tapNoor(tester);
      expect(said(speech).last, sentence);
      final left = order.length - i - 1;
      expect(
        find.text(switch (left) {
          0 => 'no more line',
          1 => 'And 1 more thing',
          _ => 'And $left more things',
        }),
        left == 0 ? findsNothing : findsOneWidget,
      );
    }
    expect(find.byKey(const Key('assistant-more')), findsNothing);
    // After the last one, a tap starts again from the most important.
    await tapNoor(tester);
    expect(said(speech).last, order.first);
    expect(said(speech), hasLength(5));
  });

  testWidgets('a tap while she speaks stops her', (tester) async {
    final data = AssistantBackend()..occurrences.add(occurrenceJson(at: _now));
    final speech = FakeSpeech()..hold = Completer<void>();
    await openHome(tester, data, speech: speech);

    await tester.tap(find.byKey(const Key('assistant-bubble')));
    await tester.pump();
    expect(said(speech), ["It's time for your medicine."]);
    final stopsBefore = speech.stops;

    await tester.tap(find.byKey(const Key('assistant-bubble')));
    await tester.pumpAndSettle();
    expect(speech.stops, greaterThan(stopsBefore));
    // Stopping does not say the next thing.
    expect(said(speech), hasLength(1));
  });

  testWidgets('nothing today: a tap says so calmly', (tester) async {
    final speech = await openHome(tester, AssistantBackend());

    await tapNoor(tester);

    expect(said(speech), ['Nothing is waiting for you right now.']);
    expect(find.byKey(const Key('assistant-more')), findsNothing);
  });

  testWidgets('a dose not yet at its time is not in the summary', (
    tester,
  ) async {
    // Open for answers already (1 hour before), but its time has not come.
    final data = AssistantBackend()
      ..occurrences.add(
        occurrenceJson(at: _now.add(const Duration(minutes: 30))),
      );
    final speech = await openHome(tester, data);

    await tapNoor(tester);
    expect(said(speech), ['Nothing is waiting for you right now.']);
  });

  testWidgets('"Say names aloud" names the medicine', (tester) async {
    final data = AssistantBackend()
      ..occurrences.addAll([
        occurrenceJson(at: _now),
        occurrenceJson(sourceId: 'm2', name: 'Aspirin', at: _now),
      ]);
    final speech = await openHome(
      tester,
      data,
      settings: const AssistantSettings(sayNames: true),
    );

    await tapNoor(tester);
    expect(said(speech), ["It's time for your Amlodipine 5 mg and Aspirin."]);
  });

  testWidgets('overdue: never blames; asks to check with the doctor', (
    tester,
  ) async {
    final data = AssistantBackend()
      ..occurrences.add(
        occurrenceJson(at: _now.subtract(const Duration(hours: 3))),
      );
    final speech = await openHome(tester, data);

    await tapNoor(tester);
    expect(said(speech), [
      'A dose is past its time. Ask your doctor before taking it.',
    ]);
    for (final text in said(speech)) {
      expect(text.toLowerCase(), isNot(contains('forgot')));
      expect(text.toLowerCase(), isNot(contains('missed')));
    }
  });

  testWidgets('several overdue doses, with names', (tester) async {
    final data = AssistantBackend()
      ..occurrences.addAll([
        occurrenceJson(at: _now.subtract(const Duration(hours: 3))),
        occurrenceJson(
          sourceId: 'm2',
          name: 'Aspirin',
          at: _now.subtract(const Duration(hours: 4)),
        ),
      ]);
    final speech = await openHome(
      tester,
      data,
      settings: const AssistantSettings(sayNames: true),
    );

    await tapNoor(tester);
    expect(said(speech).single, contains('are past their time'));
    expect(said(speech).single, contains('Aspirin'));
    expect(said(speech).single, contains('Ask your doctor before taking them'));
  });

  testWidgets('Arabic: Egyptian wording, the Arabic voice and the hint', (
    tester,
  ) async {
    final data = AssistantBackend(language: 'ar')
      ..occurrences.addAll([
        occurrenceJson(at: _now.subtract(const Duration(minutes: 5))),
        occurrenceJson(
          sourceId: 'm2',
          at: _now.subtract(const Duration(hours: 3)),
        ),
      ]);
    final speech = await openHome(tester, data, language: 'ar');
    expect(bubbleText(tester), 'دوس هنا وأنا أقولك عندك إيه النهارده');

    // The test patient is a woman: «اسألي … تاخديها». Overdue comes first.
    await tapNoor(tester);
    expect(said(speech), [
      'فيه جرعة فات ميعادها. اسألي دكتورك قبل ما تاخديها.',
    ]);
    expect(find.text('وعندك حاجة كمان'), findsOneWidget);
    await tapNoor(tester);
    expect(said(speech).last, 'جه ميعاد دواك.');
    expect(speech.spoken.map((s) => s.language), everyElement('ar'));
  });

  testWidgets('Arabic: "And X more things" for 2 and 3', (tester) async {
    final data = AssistantBackend(language: 'ar')
      ..occurrences.addAll([
        occurrenceJson(at: _now.subtract(const Duration(minutes: 5))),
        occurrenceJson(
          sourceId: 'm2',
          at: _now.subtract(const Duration(hours: 3)),
        ),
      ])
      ..notifications.add(notificationJson('instruction_delivered'))
      ..exercises.add(exerciseJson(_now.add(const Duration(minutes: 10))));
    await openHome(tester, data, language: 'ar');

    await tapNoor(tester);
    expect(find.text('وعندك 3 حاجات كمان'), findsOneWidget);
    await tapNoor(tester);
    expect(find.text('وعندك حاجتين كمان'), findsOneWidget);
  });

  testWidgets('Arabic: masculine when the profile has no gender', (
    tester,
  ) async {
    final data = AssistantBackend(language: 'ar', gender: null)
      ..occurrences.add(
        occurrenceJson(at: _now.subtract(const Duration(hours: 3))),
      );
    final speech = await openHome(tester, data, language: 'ar');

    await tapNoor(tester);
    expect(said(speech), ['فيه جرعة فات ميعادها. اسأل دكتورك قبل ما تاخدها.']);
  });

  testWidgets('Arabic with names: the Arabic product name', (tester) async {
    final data = AssistantBackend(language: 'ar')
      ..occurrences.add(occurrenceJson(at: _now, nameAr: 'أملوديبين'));
    final speech = await openHome(
      tester,
      data,
      language: 'ar',
      settings: const AssistantSettings(sayNames: true),
    );

    await tapNoor(tester);
    expect(said(speech), ['جه ميعاد دوا أملوديبين.']);
  });

  testWidgets('the voice switched off: a tap still says it, as asked', (
    tester,
  ) async {
    final data = AssistantBackend()..occurrences.add(occurrenceJson(at: _now));
    final speech = await openHome(
      tester,
      data,
      settings: const AssistantSettings(voiceOn: false),
    );
    expect(speech.spoken, isEmpty);

    await tapNoor(tester);
    expect(said(speech), ["It's time for your medicine."]);
  });

  testWidgets('no voice for the language: the text with a note, never '
      'another voice', (tester) async {
    final data = AssistantBackend()..occurrences.add(occurrenceJson(at: _now));
    final speech = FakeSpeech()..voices.remove('en');
    await openHome(tester, data, speech: speech);

    await tapNoor(tester);
    expect(speech.spoken, isEmpty);
    expect(bubbleText(tester), "It's time for your medicine.");
    expect(
      find.textContaining('This phone has no English voice'),
      findsOneWidget,
    );
  });

  testWidgets('the engine fails: the text with a note', (tester) async {
    final data = AssistantBackend()..occurrences.add(occurrenceJson(at: _now));
    final speech = FakeSpeech()..fail = true;
    await openHome(tester, data, speech: speech);

    await tapNoor(tester);
    expect(
      find.text(
        'The phone could not speak this time, so the text is shown instead.',
      ),
      findsOneWidget,
    );
  });

  testWidgets('new instructions: in the summary, never their content', (
    tester,
  ) async {
    final data = AssistantBackend()
      ..notifications.add(notificationJson('instruction_delivered'));
    final speech = await openHome(tester, data);

    await tapNoor(tester);
    expect(said(speech), ['Your doctor has sent you new instructions.']);
  });

  testWidgets('a read instruction notification is not in the summary', (
    tester,
  ) async {
    final data = AssistantBackend()
      ..notifications.add(notificationJson('instruction_delivered', read: true))
      ..notifications.add(notificationJson('referral_accepted'));
    final speech = await openHome(tester, data);

    await tapNoor(tester);
    expect(said(speech), ['Nothing is waiting for you right now.']);
  });

  testWidgets('exercises: "coming up soon" within 15 minutes, otherwise '
      '"later today"', (tester) async {
    final data = AssistantBackend()
      ..exercises.add(exerciseJson(_now.add(const Duration(minutes: 40))));
    final speech = await openHome(tester, data);
    await tapNoor(tester);
    expect(said(speech).last, 'You have exercises later today.');

    data.exercises
      ..clear()
      ..add(exerciseJson(_now.add(const Duration(minutes: 10))));
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pumpAndSettle();

    await tapNoor(tester);
    expect(said(speech).last, 'Your exercises are coming up soon.');
  });

  testWidgets('an exercise with names', (tester) async {
    final data = AssistantBackend()
      ..exercises.add(exerciseJson(_now.add(const Duration(minutes: 10))));
    final speech = await openHome(
      tester,
      data,
      settings: const AssistantSettings(sayNames: true),
    );

    await tapNoor(tester);
    expect(said(speech), ['Your exercises are coming up soon: Sit to stand.']);
  });

  testWidgets('speech stops when the app goes to the background, and '
      'nothing is said there', (tester) async {
    final data = AssistantBackend()..occurrences.add(occurrenceJson(at: _now));
    final speech = await openHome(tester, data);
    await tapNoor(tester);
    final stopsBefore = speech.stops;

    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
    await tester.pump();
    expect(speech.stops, greaterThan(stopsBefore));

    // Something new arrives while in the background: nothing is said.
    data.notifications.add(notificationJson('instruction_delivered'));
    final container = ProviderScope.containerOf(
      tester.element(find.byType(ElderCareApp)),
    );
    container.invalidate(unreadCountProvider);
    await tester.pump(const Duration(seconds: 1));
    expect(said(speech), ["It's time for your medicine."]);

    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pumpAndSettle();
  });

  testWidgets('doctors and physiotherapists have no assistant on Home', (
    tester,
  ) async {
    final data = AssistantBackend();
    data.backend.on('GET', '/profiles/me', (_) => FakeResponse.error(404, 'x'));
    final speech = await openHome(tester, data, role: UserRole.doctor);

    expect(find.byKey(const Key('assistant-bubble')), findsNothing);
    expect(speech.spoken, isEmpty);
  });

  // 2x on every screen is checked by the elderly-mode sweep.
  for (final scale in [1.5]) {
    for (final language in ['en', 'ar']) {
      testWidgets('large text (${scale}x) has no overflow, $language', (
        tester,
      ) async {
        final data = AssistantBackend(language: language)
          ..occurrences.add(occurrenceJson(at: _now))
          ..occurrences.add(
            occurrenceJson(
              sourceId: 'm2',
              at: _now.subtract(const Duration(hours: 3)),
            ),
          );
        await pumpApp(
          tester,
          backend: data.backend,
          storage: MemoryTokenStorage(session('a', 'r')),
          languageStore: MemoryLanguageStore(language),
          speech: FakeSpeech()..voices.clear(),
          textScale: scale,
          overrides: [clockProvider.overrideWithValue(() => _now)],
        );

        await tapNoor(tester);
        await tapNoor(tester);
        expect(find.byKey(const Key('assistant-note')), findsOneWidget);
        expect(find.byKey(const Key('assistant-more')), findsNothing);
        await tapNoor(tester);
        expect(find.byKey(const Key('assistant-more')), findsOneWidget);
        expect(tester.takeException(), isNull);
      });
    }
  }

  group('Noor introduces herself once (M16, D1)', () {
    testWidgets('on the first sign-in, said and shown even with nothing '
        'today, then never again', (tester) async {
      final store = MemoryAssistantSettingsStore(
        const AssistantSettings(largerTextAsked: true),
      );
      final speech = await openHome(tester, AssistantBackend(), store: store);

      expect(said(speech), ["I'm Noor. I remind you; your doctor decides."]);
      expect(
        bubbleText(tester),
        "I'm Noor. I remind you; your doctor decides.",
      );
      // The bubble invites a tap under the introduction.
      expect(find.byKey(const Key('assistant-hint')), findsOneWidget);
      expect(store.settings.noorIntroduced, isTrue);
    });

    testWidgets('waits until the larger-text question is answered; never '
        'speaks while it is on screen', (tester) async {
      final store = MemoryAssistantSettingsStore(const AssistantSettings());
      final speech = await openHome(tester, AssistantBackend(), store: store);

      expect(find.byKey(const Key('larger-text-question')), findsOneWidget);
      // Time passes with the question open: still silent, not introduced.
      await tester.pump(const Duration(minutes: 2));
      expect(speech.spoken, isEmpty);
      expect(store.settings.noorIntroduced, isFalse);

      await tester.tap(find.byKey(const Key('larger-text-yes')));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('larger-text-question')), findsNothing);
      expect(said(speech), ["I'm Noor. I remind you; your doctor decides."]);
      expect(store.settings.noorIntroduced, isTrue);
    });

    testWidgets('dismissed question (Not now): she introduces herself after', (
      tester,
    ) async {
      final store = MemoryAssistantSettingsStore(const AssistantSettings());
      final speech = await openHome(tester, AssistantBackend(), store: store);
      expect(speech.spoken, isEmpty);

      await tester.tap(find.byKey(const Key('larger-text-not-now')));
      await tester.pumpAndSettle();
      expect(said(speech), ["I'm Noor. I remind you; your doctor decides."]);
    });

    testWidgets('then waits for the permission question too', (tester) async {
      final speech = FakeSpeech();
      final store = MemoryAssistantSettingsStore(const AssistantSettings());
      await pumpApp(
        tester,
        backend: AssistantBackend().backend,
        storage: MemoryTokenStorage(session('a', 'r')),
        assistantStore: store,
        languageStore: MemoryLanguageStore('en'),
        speech: speech,
        reminders: FakeLocalReminders()..notificationsAllowed = false,
        overrides: [clockProvider.overrideWithValue(() => _now)],
      );

      await tester.tap(find.byKey(const Key('larger-text-not-now')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('permission-question')), findsOneWidget);
      await tester.pump(const Duration(minutes: 2));
      expect(speech.spoken, isEmpty);

      await tester.tap(find.byKey(const Key('permission-later')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('permission-question')), findsNothing);
      expect(said(speech), ["I'm Noor. I remind you; your doctor decides."]);
    });

    testWidgets('not again once introduced', (tester) async {
      final speech = await openHome(tester, AssistantBackend());

      expect(speech.spoken, isEmpty);
    });

    testWidgets('in Arabic, as agreed', (tester) async {
      final speech = await openHome(
        tester,
        AssistantBackend(language: 'ar'),
        language: 'ar',
        introduced: false,
      );

      expect(said(speech), [
        'أنا نور، بفكّرك بمواعيدك، والدكتور هو اللي بيقرر',
      ]);
      expect(speech.spoken.first.language, 'ar');
    });

    testWidgets('with her voice off: shown, not said', (tester) async {
      final store = MemoryAssistantSettingsStore(
        const AssistantSettings(largerTextAsked: true, voiceOn: false),
      );
      final speech = await openHome(tester, AssistantBackend(), store: store);

      expect(speech.spoken, isEmpty);
      expect(
        bubbleText(tester),
        "I'm Noor. I remind you; your doctor decides.",
      );
      expect(store.settings.noorIntroduced, isTrue);
    });

    testWidgets('after the introduction a tap gives the summary', (
      tester,
    ) async {
      final data = AssistantBackend()
        ..occurrences.add(occurrenceJson(at: _now));
      final speech = await openHome(tester, data, introduced: false);

      await tapNoor(tester);
      expect(said(speech), [
        "I'm Noor. I remind you; your doctor decides.",
        "It's time for your medicine.",
      ]);
    });

    testWidgets('her name is shown above the sentence, not read out', (
      tester,
    ) async {
      await openHome(tester, AssistantBackend());

      expect(find.byKey(const Key('assistant-name')), findsOneWidget);
      expect(find.text('Noor'), findsOneWidget);
      expect(find.byKey(const Key('noor-picture')), findsOneWidget);
      // The picture sits inside the bubble card (Figma "Noor bubble").
      expect(
        find.descendant(
          of: find.byKey(const Key('assistant-bubble')),
          matching: find.byKey(const Key('assistant-avatar')),
        ),
        findsOneWidget,
      );
    });
  });
}
