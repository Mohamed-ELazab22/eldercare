import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/core/theme/app_colors.dart';
import 'package:eldercare/core/time/clock.dart';
import 'package:eldercare/core/widgets/main_background.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../support/app_harness.dart';
import '../support/elderly_fixtures.dart';
import '../support/fake_backend.dart';

/// The background gradient (Figma) is applied once, through the theme's page
/// transitions, so every page of every role has it, and app bars and
/// Scaffolds are transparent over it.
void main() {
  LinearGradient gradientOf(WidgetTester tester) {
    final box = tester.widget<DecoratedBox>(
      find.byKey(const Key('main-background')).last,
    );
    return (box.decoration as BoxDecoration).gradient! as LinearGradient;
  }

  void expectGradientBehindTransparentBars(WidgetTester tester) {
    expect(find.byKey(const Key('main-background')), findsWidgets);
    final g = gradientOf(tester);
    expect(g.colors.first, AppColors.backgroundTop);
    expect(g.colors.last, AppColors.background);
    expect(g.stops, [0, mainBackgroundStop, 1]);
    for (final bar in tester.widgetList<AppBar>(find.byType(AppBar))) {
      expect(bar.backgroundColor, isNull); // so the theme's transparent applies
    }
    final theme = Theme.of(tester.element(find.byType(Scaffold).last));
    expect(theme.scaffoldBackgroundColor, Colors.transparent);
    expect(theme.appBarTheme.backgroundColor, Colors.transparent);
  }

  for (final role in UserRole.values) {
    for (final language in ['ar', 'en']) {
      testWidgets('${role.apiName} Home, $language', (tester) async {
        await pumpApp(
          tester,
          backend: richBackend(language: language, role: role),
          storage: MemoryTokenStorage(session('a', 'r', role: role)),
          languageStore: MemoryLanguageStore(language),
          overrides: [clockProvider.overrideWithValue(() => now)],
        );
        expectGradientBehindTransparentBars(tester);
      });
    }
  }

  testWidgets('signed out: the welcome screen', (tester) async {
    await pumpApp(tester, backend: FakeBackend());
    expectGradientBehindTransparentBars(tester);
  });

  testWidgets('an inner screen: About', (tester) async {
    await pumpApp(
      tester,
      backend: richBackend(language: 'en', role: UserRole.patient),
      storage: MemoryTokenStorage(session('a', 'r')),
      overrides: [clockProvider.overrideWithValue(() => now)],
    );
    await pushRoute(tester, '/profile/about');
    expect(find.text('About ElderCare'), findsOneWidget);
    expectGradientBehindTransparentBars(tester);
  });

  testWidgets('the gradient stays still while the content scrolls, at 2x', (
    tester,
  ) async {
    await pumpApp(
      tester,
      backend: richBackend(language: 'ar', role: UserRole.patient),
      storage: MemoryTokenStorage(session('a', 'r')),
      languageStore: MemoryLanguageStore('ar'),
      overrides: [clockProvider.overrideWithValue(() => now)],
      textScale: 2.0,
    );
    final background = find.byKey(const Key('main-background')).last;
    final before = tester.getRect(background);
    final content = find.byType(Scrollable).first;
    final contentBefore = tester.getTopLeft(
      find.byKey(const Key('assistant-bubble')),
    );

    await tester.drag(content, const Offset(0, -300));
    await tester.pumpAndSettle();

    expect(tester.getRect(background), before);
    expect(before.top, 0);
    expect(
      tester.getTopLeft(find.byKey(const Key('assistant-bubble'))).dy,
      lessThan(contentBefore.dy),
    );
    expect(tester.takeException(), isNull);
  });
}
