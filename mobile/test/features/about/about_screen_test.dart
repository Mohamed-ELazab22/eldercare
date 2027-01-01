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
      // Phone test (2027-01-01): a short page. Logo, name, version, purpose,
      // one DDInter line with its site, the licences button.
      expect(find.text('ElderCare'), findsWidgets);
      expect(find.byKey(const Key('about-version')), findsOneWidget);
      expect(find.textContaining('0.1.0'), findsOneWidget);
      expect(
        find.text(
          language == 'en'
              ? 'A version for research and teaching. It does not replace '
                    'seeing a doctor.'
              : 'نسخة لأغراض البحث والتعليم، ولا تغني عن استشارة الطبيب',
        ),
        findsOneWidget,
      );
      expect(find.textContaining('DDInter 2.0'), findsOneWidget);
      expect(find.textContaining('ddinter2.scbdd.com'), findsOneWidget);
      // Gone: the brand-list line and DDInter's long terms paragraph.
      expect(find.textContaining('45'), findsNothing);
      expect(find.textContaining('CC BY-NC-SA'), findsNothing);
      expect(find.textContaining('necessarily'), findsNothing);
      expect(find.textContaining('بالضرورة'), findsNothing);
      expect(tester.takeException(), isNull);
      await expectAccessibleTapTargets(tester);

      await scrollTo(tester, find.byKey(const Key('open-licences')));
      await tester.tap(find.byKey(const Key('open-licences')));
      await tester.pumpAndSettle();
      expect(find.byType(LicensePage), findsOneWidget);
    });
  }
}
