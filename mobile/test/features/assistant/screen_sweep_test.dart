import 'package:eldercare/app.dart';
import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/core/routing/app_router.dart';
import 'package:eldercare/core/time/clock.dart';
import 'package:eldercare/features/assistant/assistant_settings.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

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

void main() {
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
