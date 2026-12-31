import 'package:eldercare/app.dart';
import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/core/routing/app_router.dart';
import 'package:eldercare/core/time/clock.dart';
import 'package:eldercare/features/assistant/assistant_settings.dart';
import 'package:eldercare/features/care/enter_code_screen.dart';
import 'package:eldercare/features/care/invite_screen.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../support/app_harness.dart';
import '../support/care_fixtures.dart';
import '../support/elderly_fixtures.dart';
import '../support/fake_backend.dart';

/// M16 bottom navigation: four tabs per role, shown only on those four
/// screens; a tab replaces the screens (Back never walks across tabs).
/// Synthetic data only.

Map<String, dynamic> _referral(String id, String status, String patient) => {
  'view': 'full',
  'id': id,
  'status': status,
  'reason': 'Knee stiffness',
  'goals': null,
  'precautions': null,
  'rejection_reason': null,
  'cancel_reason': null,
  'patient': {'user_id': 'u-$id', 'full_name': patient, 'age': 76},
  'doctor': {'user_id': 'd1', 'full_name': 'Dr. Mona Adel', 'age': null},
  'physiotherapist': {'user_id': 'f1', 'full_name': 'Omar Hassan', 'age': null},
  'documents': const [],
  'has_plan': false,
  'created_at': '2026-12-20T10:00:00Z',
  'patient_consented_at': null,
};

Future<GoRouter> _open(
  WidgetTester tester,
  UserRole role, {
  FakeBackend? backend,
  double textScale = 1.0,
  bool elderly = false,
  String language = 'en',
}) async {
  await pumpApp(
    tester,
    backend: backend ?? richBackend(language: language, role: role),
    storage: MemoryTokenStorage(session('a', 'r', role: role)),
    assistantStore: MemoryAssistantSettingsStore(
      AssistantSettings(elderlyMode: elderly, largerTextAsked: true),
    ),
    languageStore: MemoryLanguageStore(language),
    textScale: textScale,
    overrides: [clockProvider.overrideWithValue(() => now)],
  );
  return ProviderScope.containerOf(tester.element(find.byType(ElderCareApp)))
      .read(routerProvider);
}

String _path(GoRouter router) =>
    router.routerDelegate.currentConfiguration.uri.path;

Finder _navItem(String path) => find.byKey(Key('nav-$path'));

void main() {
  testWidgets('patient: Home, My medicines, My exercises, Profile', (
    tester,
  ) async {
    final router = await _open(tester, UserRole.patient);

    final bar = find.byKey(const Key('app-nav-bar'));
    expect(bar, findsOneWidget);
    for (final label in ['Home', 'My medicines', 'My exercises', 'Profile']) {
      expect(find.descendant(of: bar, matching: find.text(label)), findsOne);
    }

    await tester.tap(_navItem('/patient/medications'));
    await tester.pumpAndSettle();
    expect(_path(router), '/patient/medications');
    expect(find.byKey(const Key('app-nav-bar')), findsOneWidget);

    await tester.tap(_navItem('/patient/rehabilitation'));
    await tester.pumpAndSettle();
    expect(_path(router), '/patient/rehabilitation');

    await tester.tap(_navItem('/profile'));
    await tester.pumpAndSettle();
    expect(_path(router), '/profile');

    await tester.tap(_navItem('/patient'));
    await tester.pumpAndSettle();
    expect(_path(router), '/patient');
    expect(find.byKey(const Key('greeting')), findsOneWidget);
    await expectAccessibleTapTargets(tester);
  });

  testWidgets('the bar is not on other screens (they open on top)', (
    tester,
  ) async {
    final router = await _open(tester, UserRole.patient);
    for (final path in [
      '/patient/records',
      '/patient/care-team',
      '/patient/food',
      '/notifications',
      '/profile/assistant',
    ]) {
      router.go(path);
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('app-nav-bar')), findsNothing, reason: path);
    }
    router.go('/patient');
    await tester.pumpAndSettle();
    await tester.pump(const Duration(minutes: 1));
  });

  testWidgets('the selected tab is marked for screen readers', (tester) async {
    await _open(tester, UserRole.patient);
    final handle = tester.ensureSemantics();
    expect(
      tester.getSemantics(_navItem('/patient')),
      isSemantics(label: 'Home', isSelected: true, isButton: true),
    );
    expect(
      tester.getSemantics(_navItem('/profile')),
      isSemantics(label: 'Profile', isSelected: false, isButton: true),
    );
    handle.dispose();
  });

  testWidgets('doctor: Requests gathers Enter a code, Invite and the open '
      'codes', (tester) async {
    final backend = richBackend(language: 'en', role: UserRole.doctor)
      ..on(
        'GET',
        '/invitations',
        (_) => FakeResponse(200, {
          'items': [
            invitationJson(scopes: null),
            invitationJson(id: 'i2', code: 'WXYZ-1234', status: 'accepted'),
          ],
        }),
      );
    final router = await _open(tester, UserRole.doctor, backend: backend);
    final bar = find.byKey(const Key('app-nav-bar'));
    for (final label in ['Home', 'Patients', 'Requests', 'Profile']) {
      expect(find.descendant(of: bar, matching: find.text(label)), findsOne);
    }

    await tester.tap(_navItem('/doctor/requests'));
    await tester.pumpAndSettle();
    expect(_path(router), '/doctor/requests');
    expect(find.byKey(const Key('open-invitation-i1')), findsOneWidget);
    expect(find.byKey(const Key('open-invitation-i2')), findsNothing);

    await tester.tap(find.byKey(const Key('requests-enter-code')));
    await tester.pumpAndSettle();
    expect(find.byType(EnterCodeScreen), findsOneWidget);
    expect(find.byKey(const Key('app-nav-bar')), findsNothing);
    await tester.pageBack();
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('requests-invite')));
    await tester.pumpAndSettle();
    expect(find.byType(InviteScreen), findsOneWidget);
    expect(find.byKey(const Key('app-nav-bar')), findsNothing);

    router.go('/doctor/patients');
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('app-nav-bar')), findsOneWidget);
  });

  testWidgets('physiotherapist: Patients lists the accepted referrals; '
      'Requests lists them all', (tester) async {
    final backend = richBackend(language: 'en', role: UserRole.physiotherapist)
      ..on(
        'GET',
        '/referrals',
        (_) => FakeResponse(200, {
          'items': [
            _referral('r1', 'accepted', 'Sara Ali'),
            _referral('r2', 'pending', 'Hoda Kamel'),
          ],
        }),
      );
    final router = await _open(
      tester,
      UserRole.physiotherapist,
      backend: backend,
    );

    await tester.tap(_navItem('/physiotherapist/patients'));
    await tester.pumpAndSettle();
    expect(_path(router), '/physiotherapist/patients');
    expect(find.byKey(const Key('referral-r1')), findsOneWidget);
    expect(find.byKey(const Key('referral-r2')), findsNothing);

    await tester.tap(_navItem('/physiotherapist/referrals'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('referral-r1')), findsOneWidget);
    expect(find.byKey(const Key('referral-r2')), findsOneWidget);
  });

  testWidgets('physiotherapist with no accepted referral sees a calm empty '
      'line', (tester) async {
    await _open(tester, UserRole.physiotherapist);
    await tester.tap(_navItem('/physiotherapist/patients'));
    await tester.pumpAndSettle();
    expect(
      find.text('No active patients yet. Accepted referrals appear here.'),
      findsOneWidget,
    );
  });

  testWidgets('Arabic: patient labels are Egyptian, the bar is right-to-left', (
    tester,
  ) async {
    await _open(tester, UserRole.patient, language: 'ar');
    final bar = find.byKey(const Key('app-nav-bar'));
    for (final label in ['الرئيسية', 'أدويتي', 'تماريني', 'حسابي']) {
      expect(find.descendant(of: bar, matching: find.text(label)), findsOne);
    }
    // Home is the first tab, so in Arabic it is on the right.
    expect(
      tester.getCenter(_navItem('/patient')).dx,
      greaterThan(tester.getCenter(_navItem('/profile')).dx),
    );
  });

  for (final elderly in [false, true]) {
    testWidgets('2x text, elderly ${elderly ? 'on' : 'off'}: icons only, each '
        'still named, 64 dp high', (tester) async {
      await _open(tester, UserRole.doctor, textScale: 2.0, elderly: elderly);
      final bar = find.byKey(const Key('app-nav-bar'));
      expect(
        find.descendant(of: bar, matching: find.byType(Text)),
        findsNothing,
      );
      expect(find.byTooltip('Requests'), findsOneWidget);
      expect(
        tester.getSize(_navItem('/doctor/requests')).height,
        greaterThanOrEqualTo(64),
      );
      expect(tester.takeException(), isNull);
      await expectAccessibleTapTargets(tester);
    });
  }

  testWidgets('1.5x text in Arabic: labels stay and nothing overflows', (
    tester,
  ) async {
    await _open(
      tester,
      UserRole.physiotherapist,
      textScale: 1.5,
      language: 'ar',
    );
    final bar = find.byKey(const Key('app-nav-bar'));
    expect(find.descendant(of: bar, matching: find.text('الطلبات')), findsOne);
    expect(tester.takeException(), isNull);
  });
}
