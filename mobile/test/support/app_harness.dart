import 'package:eldercare/app.dart';
import 'package:eldercare/core/l10n/locale_provider.dart';
import 'package:eldercare/core/routing/app_router.dart';
import 'package:eldercare/features/assistant/assistant_settings.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'fake_backend.dart';

/// Starts the whole app against a fake server, on a typical phone screen
/// (411 x 891 logical pixels), optionally with large system text.
Future<void> pumpApp(
  WidgetTester tester, {
  required FakeBackend backend,
  MemoryTokenStorage? storage,
  FakeDocumentFiles? documentFiles,
  FakeLocalReminders? reminders,
  MemoryLanguageStore? languageStore,
  MemoryAssistantSettingsStore? assistantStore,
  FakeSpeech? speech,
  FakeDeviceSettings? device,
  String phoneZone = 'Africa/Cairo',
  List<Override> overrides = const [],
  double textScale = 1.0,
}) async {
  tester.view.physicalSize = const Size(1080, 2340);
  tester.view.devicePixelRatio = 1080 / 411;
  tester.platformDispatcher.textScaleFactorTestValue = textScale;
  addTearDown(tester.view.reset);
  addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);

  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        ...fakeServer(
          backend,
          storage ?? MemoryTokenStorage(),
          documentFiles: documentFiles,
          reminders: reminders,
          languageStore: languageStore,
          assistantStore: assistantStore,
          speech: speech,
          device: device,
          phoneZone: phoneZone,
        ),
        // As main() does: the app starts in the language saved on the phone.
        if (languageStore?.code case final code?)
          savedLocaleProvider.overrideWithValue(Locale(code)),
        // As main() does: the assistant settings saved on the phone apply
        // from the first frame.
        // Tests about other screens start as if the first-launch questions
        // ("Would you like larger text?", then the reminder permissions)
        // were already answered and Noor had already introduced herself
        // (she says it on the first sign-in).
        savedAssistantSettingsProvider.overrideWithValue(
          assistantStore?.settings ??
              const AssistantSettings(
                largerTextAsked: true,
                noorIntroduced: true,
                permissionsAsked: true,
              ),
        ),
        ...overrides,
      ],
      child: const ElderCareApp(),
    ),
  );
  await tester.pumpAndSettle();
}

/// Switches the app language with the button in the app bar.
Future<void> switchLanguage(WidgetTester tester) async {
  await tester.tap(find.byKey(const Key('language-switch')).first);
  await tester.pumpAndSettle();
}

/// Sets the app language directly (for screens without a language button).
Future<void> setLanguage(WidgetTester tester, String code) async {
  final element = tester.element(find.byType(ElderCareApp));
  ProviderScope.containerOf(element)
      .read(localeProvider.notifier)
      .setLocale(Locale(code));
  await tester.pumpAndSettle();
}

TextDirection directionOf(WidgetTester tester, Finder finder) =>
    Directionality.of(tester.element(finder));

/// Touch targets at least 48 x 48 dp, and every tappable thing has a label.
Future<void> expectAccessibleTapTargets(WidgetTester tester) async {
  await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
  await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
}

/// Opens [path] on top of the current screen, as a button would.
Future<void> pushRoute(WidgetTester tester, String path) async {
  final element = tester.element(find.byType(ElderCareApp));
  ProviderScope.containerOf(element).read(routerProvider).push(path);
  await tester.pumpAndSettle();
}

/// Scrolls the screen's list until [finder] is built and on screen. (A
/// ListView builds only what is near the screen, so ensureVisible alone cannot
/// reach items further down.) A negative [delta] scrolls back up.
Future<void> scrollTo(
  WidgetTester tester,
  Finder finder, {
  double delta = 150,
}) async {
  final list = find
      .descendant(
        of: find.byType(ListView).last,
        matching: find.byType(Scrollable),
      )
      .first;
  await tester.scrollUntilVisible(finder, delta, scrollable: list);
  await tester.pumpAndSettle();
}
