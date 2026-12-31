import 'package:eldercare/app.dart';
import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/core/routing/app_router.dart';
import 'package:eldercare/core/time/clock.dart';
import 'package:eldercare/features/assistant/assistant_settings.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart' show Key;

import '../../support/app_harness.dart';
import '../../support/elderly_fixtures.dart';
import '../../support/fake_backend.dart';

/// The M12 sweep: every screen of each role at 1.5x and 2x phone text, in
/// English and Arabic, with elderly mode off and on. Fails on any overflow
/// or layout error. Screens whose data is not scripted show their error
/// state, which is checked too.
const screens = {
  UserRole.patient: [
    '/patient',
    '/patient/medications',
    '/patient/adherence',
    '/patient/food',
    '/patient/food/settings',
    '/patient/rehabilitation',
    '/patient/instructions',
    '/patient/records',
    '/patient/care-team',
    '/patient/enter-code',
    '/notifications',
    '/profile',
    '/profile/edit',
    '/profile/assistant',
    '/profile/about',
    '/profile/password',
    '/profile/deactivate',
  ],
  UserRole.doctor: [
    '/doctor',
    '/doctor/patients',
    '/doctor/patients/p1',
    '/doctor/invite',
    '/doctor/requests',
    '/doctor/physiotherapists',
    '/notifications',
    '/profile',
    '/profile/edit',
    '/profile/assistant',
  ],
  UserRole.physiotherapist: [
    '/physiotherapist',
    '/physiotherapist/referrals',
    '/physiotherapist/patients',
    '/notifications',
    '/profile',
    '/profile/assistant',
  ],
};

/// Signed out (M16 onboarding): the role choice, sign-in, and the sign-up
/// form of each role (the patient one has gender and date of birth).
const signedOutScreens = [
  '/welcome',
  '/login',
  '/login?role=doctor',
  '/register?role=patient',
  '/register?role=doctor',
  '/register?role=physiotherapist',
];

void main() {
  for (final scale in [1.5, 2.0]) {
    for (final language in ['en', 'ar']) {
      for (final elderly in [false, true]) {
        testWidgets('signed out, ${scale}x, $language, '
            'elderly ${elderly ? 'on' : 'off'}', (tester) async {
          await pumpApp(
            tester,
            backend: FakeBackend(),
            assistantStore: MemoryAssistantSettingsStore(
              AssistantSettings(elderlyMode: elderly, largerTextAsked: true),
            ),
            languageStore: MemoryLanguageStore(language),
            textScale: scale,
          );
          final router = ProviderScope.containerOf(
            tester.element(find.byType(ElderCareApp)),
          ).read(routerProvider);
          for (final path in signedOutScreens) {
            router.go(path);
            await tester.pumpAndSettle();
            expect(tester.takeException(), isNull, reason: path);
            // The consent error and every field error shown at once.
            final submit = find.byKey(const Key('register-button'));
            if (submit.evaluate().isNotEmpty) {
              await tester.ensureVisible(submit);
              await tester.pumpAndSettle();
              await tester.tap(submit);
              await tester.pumpAndSettle();
              expect(tester.takeException(), isNull, reason: '$path errors');
            }
          }
        });

        for (final role in UserRole.values) {
          testWidgets('consent screen, ${role.apiName}, ${scale}x, $language, '
              'elderly ${elderly ? 'on' : 'off'}', (tester) async {
            final json = tokensJson('a', 'r', role: role);
            await pumpApp(
              tester,
              backend: FakeBackend(),
              storage: MemoryTokenStorage(
                Session.fromJson({
                  ...json,
                  'user': {
                    ...json['user'] as Map<String, dynamic>,
                    'consent_needed': true,
                  },
                }),
              ),
              assistantStore: MemoryAssistantSettingsStore(
                AssistantSettings(elderlyMode: elderly, largerTextAsked: true),
              ),
              languageStore: MemoryLanguageStore(language),
              textScale: scale,
            );
            final agree = find.byKey(const Key('consent-agree'));
            await scrollTo(tester, agree);
            await tester.tap(agree);
            await tester.pumpAndSettle();
            expect(tester.takeException(), isNull);
          });
        }
      }
    }
  }

  for (final MapEntry(key: role, value: paths) in screens.entries) {
    for (final scale in [1.5, 2.0]) {
      for (final language in ['en', 'ar']) {
        for (final elderly in [false, true]) {
          testWidgets('${role.apiName}, ${scale}x, $language, '
              'elderly ${elderly ? 'on' : 'off'}', (tester) async {
            await pumpApp(
              tester,
              backend: richBackend(language: language, role: role),
              storage: MemoryTokenStorage(session('a', 'r', role: role)),
              assistantStore: MemoryAssistantSettingsStore(
                AssistantSettings(elderlyMode: elderly, largerTextAsked: true),
              ),
              languageStore: MemoryLanguageStore(language),
              textScale: scale,
              overrides: [clockProvider.overrideWithValue(() => now)],
            );
            final router = ProviderScope.containerOf(
              tester.element(find.byType(ElderCareApp)),
            ).read(routerProvider);
            for (final path in paths) {
              router.go(path);
              await tester.pumpAndSettle();
              expect(
                router.routerDelegate.currentConfiguration.uri.path,
                path,
                reason: 'route $path',
              );
              expect(tester.takeException(), isNull, reason: path);
            }
          });
        }
      }
    }
  }
}
