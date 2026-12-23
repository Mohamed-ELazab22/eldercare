import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';
import '../../support/medications_fixtures.dart';

void main() {
  for (final language in ['en', 'ar']) {
    testWidgets('About opens from the profile and names the sources, '
        '$language, large text', (tester) async {
      await pumpApp(
        tester,
        backend: FakeBackend()
          ..on(
            'GET',
            '/profiles/me',
            (_) => FakeResponse(200, patientProfileJson()),
          ),
        storage: MemoryTokenStorage(session('a', 'r')),
        textScale: 1.5,
      );
      await pushRoute(tester, '/profile');
      if (language != 'en') await setLanguage(tester, language);
      await scrollTo(tester, find.byKey(const Key('open-about')));
      await tester.tap(find.byKey(const Key('open-about')));
      await tester.pumpAndSettle();

      expect(
        find.text(language == 'en' ? 'About ElderCare' : 'عن ElderCare'),
        findsOneWidget,
      );
      expect(find.textContaining('CC BY-NC-SA 4.0'), findsOneWidget);
      expect(tester.takeException(), isNull);
      await expectAccessibleTapTargets(tester);

      await scrollTo(tester, find.byKey(const Key('open-licences')));
      await tester.tap(find.byKey(const Key('open-licences')));
      await tester.pumpAndSettle();
      expect(find.byType(LicensePage), findsOneWidget);
    });
  }
}
