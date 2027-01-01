import 'package:eldercare/app.dart';
import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/core/routing/app_router.dart';
import 'package:eldercare/core/theme/app_theme.dart';
import 'package:eldercare/core/time/clock.dart';
import 'package:eldercare/features/assistant/assistant_settings.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/elderly_fixtures.dart';
import '../../support/fake_backend.dart';

Future<void> start(
  WidgetTester tester, {
  AssistantSettings settings = const AssistantSettings(largerTextAsked: true),
  MemoryAssistantSettingsStore? store,
  UserRole role = UserRole.patient,
  String language = 'en',
  double textScale = 1.0,
}) async {
  await pumpApp(
    tester,
    backend: richBackend(language: language, role: role),
    storage: MemoryTokenStorage(session('a', 'r', role: role)),
    assistantStore: store ?? MemoryAssistantSettingsStore(settings),
    languageStore: MemoryLanguageStore(language),
    textScale: textScale,
    overrides: [clockProvider.overrideWithValue(() => now)],
  );
}

double textScaleOn(WidgetTester tester, Finder finder) =>
    MediaQuery.textScalerOf(tester.element(finder)).scale(10) / 10;

/// Every tappable thing at least 64 x 64 dp.
const elderlyTapTargets = MinimumTapTargetGuideline(
  size: Size(64, 64),
  link: 'https://www.w3.org/WAI/WCAG21/Understanding/target-size.html',
);

void main() {
  group('text size', () {
    test('elderly mode adds 1.3x, never past 2x in total', () {
      expect(effectiveTextScale(1.0, elderly: false), 1.0);
      expect(effectiveTextScale(1.0, elderly: true), closeTo(1.3, 1e-9));
      expect(effectiveTextScale(1.5, elderly: true), closeTo(1.95, 1e-9));
      expect(effectiveTextScale(1.8, elderly: true), 2.0);
      // A phone already set larger keeps its own size.
      expect(effectiveTextScale(2.4, elderly: true), 2.4);
    });

    testWidgets('applied to the whole app when switched on', (tester) async {
      await start(
        tester,
        settings: const AssistantSettings(
          elderlyMode: true,
          largerTextAsked: true,
        ),
        textScale: 1.8,
      );
      expect(textScaleOn(tester, find.byKey(const Key('greeting'))), 2.0);
    });

    testWidgets('off: the phone\'s own size', (tester) async {
      await start(tester, textScale: 1.2);
      expect(
        textScaleOn(tester, find.byKey(const Key('greeting'))),
        closeTo(1.2, 1e-9),
      );
    });
  });

  group('first launch: "Would you like larger, clearer text?"', () {
    testWidgets('asked once; Yes turns on elderly mode and is saved', (
      tester,
    ) async {
      final store = MemoryAssistantSettingsStore();
      await start(tester, store: store);

      expect(find.text('Would you like larger, clearer text?'), findsOneWidget);
      await tester.tap(find.byKey(const Key('larger-text-yes')));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('larger-text-question')), findsNothing);
      expect(store.settings.elderlyMode, isTrue);
      expect(store.settings.largerTextAsked, isTrue);
      await scrollTo(tester, find.byKey(const Key('home-more')));
      expect(find.byKey(const Key('home-more')), findsOneWidget);
    });

    testWidgets('Not now: elderly mode stays off, and it is not asked again', (
      tester,
    ) async {
      final store = MemoryAssistantSettingsStore();
      await start(tester, store: store);

      await tester.tap(find.byKey(const Key('larger-text-not-now')));
      await tester.pumpAndSettle();
      expect(store.settings.elderlyMode, isFalse);
      expect(store.settings.largerTextAsked, isTrue);

      // The next launch.
      await tester.pumpWidget(const SizedBox());
      await start(tester, store: store);
      expect(find.byKey(const Key('larger-text-question')), findsNothing);
    });

    testWidgets('Arabic: the question in Arabic', (tester) async {
      await start(
        tester,
        store: MemoryAssistantSettingsStore(),
        language: 'ar',
      );
      expect(find.text('تحب الكلام يبقى أكبر وأوضح؟'), findsOneWidget);
      // The patient never sees "elderly" («كبار السن»).
      expect(find.textContaining('كبار السن'), findsNothing);
      expect(find.text('أيوه، كبّره'), findsOneWidget);
      expect(find.text('مش دلوقتي'), findsOneWidget);
    });

    for (final role in [UserRole.doctor, UserRole.physiotherapist]) {
      testWidgets('not asked of a ${role.apiName}', (tester) async {
        await start(tester, store: MemoryAssistantSettingsStore(), role: role);
        expect(find.byKey(const Key('larger-text-question')), findsNothing);
      });
    }
  });

  group('the simpler patient Home', () {
    const elderly = AssistantSettings(elderlyMode: true, largerTextAsked: true);

    testWidgets('keeps the assistant, Now and Overdue doses, the food card and '
        'the latest instruction; the rest is under More', (tester) async {
      await start(tester, settings: elderly);

      expect(find.byKey(const Key('assistant-bubble')), findsOneWidget);
      await scrollTo(tester, find.text('Now'));
      expect(find.text('Now'), findsOneWidget);
      await scrollTo(tester, find.text('Overdue'));
      expect(find.text('Overdue'), findsOneWidget);
      await scrollTo(tester, find.byKey(const Key('latest-instruction')));
      expect(find.textContaining('Walk 20 minutes'), findsOneWidget);
      expect(find.byKey(const Key('read-aloud-i1')), findsOneWidget);
      expect(find.byKey(const Key('role-chip')), findsNothing);
      // The other screens are hidden until More is tapped.
      expect(find.byKey(const Key('open-care-team')), findsNothing);
      expect(find.byKey(const Key('open-adherence')), findsNothing);

      await scrollTo(tester, find.byKey(const Key('home-more')));
      await tester.tap(find.byKey(const Key('home-more')));
      await tester.pumpAndSettle();
      for (final key in [
        'open-adherence',
        'open-care-team',
        'open-my-medications',
        'open-my-instructions',
        'open-my-rehabilitation',
        'open-my-records',
        'patient-profile-button',
      ]) {
        await scrollTo(tester, find.byKey(Key(key)));
        expect(find.byKey(Key(key)), findsOneWidget, reason: key);
      }
    });

    testWidgets('the food check-in card is on it', (tester) async {
      await start(tester, settings: elderly);
      await scrollTo(tester, find.text('What did you eat today?'));
      expect(find.text('What did you eat today?'), findsOneWidget);
    });

    testWidgets('every tap target is at least 64 dp', (tester) async {
      await start(tester, settings: elderly);
      await expectLater(tester, meetsGuideline(elderlyTapTargets));
      await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
    });

    testWidgets('a doctor in elderly mode: bigger targets, the usual Home', (
      tester,
    ) async {
      await start(tester, settings: elderly, role: UserRole.doctor);
      expect(find.byKey(const Key('home-more')), findsNothing);
      expect(find.byKey(const Key('open-my-patients')), findsOneWidget);
      await expectLater(tester, meetsGuideline(elderlyTapTargets));
    });

    testWidgets('switched off in the settings: the usual Home again', (
      tester,
    ) async {
      await start(tester, settings: elderly);
      final container = ProviderScope.containerOf(
        tester.element(find.byType(ElderCareApp)),
      );
      container.read(routerProvider).push('/profile/assistant');
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('elderly-mode')));
      await tester.pumpAndSettle();
      await tester.pageBack();
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('home-more')), findsNothing);
      await scrollTo(tester, find.byKey(const Key('open-care-team')));
      expect(find.byKey(const Key('open-care-team')), findsOneWidget);
    });
  });
}
