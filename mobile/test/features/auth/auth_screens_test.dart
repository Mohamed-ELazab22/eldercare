import 'package:eldercare/core/auth/session.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';

void main() {
  late FakeBackend backend;

  setUp(() => backend = FakeBackend());

  Future<void> fill(WidgetTester tester, String key, String text) =>
      tester.enterText(find.byKey(Key(key)), text);

  group('login', () {
    testWidgets('starts on the login screen when signed out', (tester) async {
      await pumpApp(tester, backend: backend);

      expect(find.text('Log in'), findsWidgets);
      expect(find.byKey(const Key('email')), findsOneWidget);
      await expectAccessibleTapTargets(tester);
    });

    testWidgets('empty form shows field errors and sends nothing', (
      tester,
    ) async {
      await pumpApp(tester, backend: backend);

      await tester.tap(find.byKey(const Key('login-button')));
      await tester.pumpAndSettle();

      expect(find.text('This field is required'), findsNWidgets(2));
      expect(backend.requests, isEmpty);
    });

    testWidgets('wrong password shows a translated message', (tester) async {
      backend.on(
        'POST',
        '/auth/login',
        (_) => FakeResponse.error(401, 'invalid_credentials'),
      );
      await pumpApp(tester, backend: backend);

      await fill(tester, 'email', 'doctor1@eldercare.example');
      await fill(tester, 'password', 'wrong-password');
      await tester.tap(find.byKey(const Key('login-button')));
      await tester.pumpAndSettle();

      expect(find.text('Email or password is incorrect.'), findsOneWidget);
      expect(find.byIcon(Icons.error_outline), findsOneWidget);
    });

    testWidgets('rate limit and network errors have their own messages', (
      tester,
    ) async {
      backend.on(
        'POST',
        '/auth/login',
        (_) => FakeResponse.error(429, 'rate_limited'),
      );
      await pumpApp(tester, backend: backend);

      await fill(tester, 'email', 'a@example.test');
      await fill(tester, 'password', 'whatever-1');
      await tester.tap(find.byKey(const Key('login-button')));
      await tester.pumpAndSettle();

      expect(
        find.text('Too many attempts. Wait a minute and try again.'),
        findsOneWidget,
      );
    });

    for (final role in UserRole.values) {
      testWidgets('login as ${role.apiName} opens that role\'s home', (
        tester,
      ) async {
        backend.on(
          'POST',
          '/auth/login',
          (_) => FakeResponse(200, tokensJson('a', 'r', role: role)),
        );
        await pumpApp(tester, backend: backend);

        await fill(tester, 'email', '${role.apiName}@example.test');
        await fill(tester, 'password', 'pw-12345678');
        await tester.tap(find.byKey(const Key('login-button')));
        await tester.pumpAndSettle();

        final chip = find.byKey(const Key('role-chip'));
        expect(chip, findsOneWidget);
        final expected = {
          UserRole.patient: 'Patient',
          UserRole.doctor: 'Doctor',
          UserRole.physiotherapist: 'Physiotherapist',
        }[role]!;
        expect(
          find.descendant(of: chip, matching: find.text(expected)),
          findsOneWidget,
        );
        expect(find.text('Home'), findsOneWidget);
      });
    }

    testWidgets('Arabic login screen is right-to-left', (tester) async {
      await pumpApp(tester, backend: backend);

      await switchLanguage(tester);

      expect(find.text('تسجيل الدخول'), findsOneWidget);
      expect(
        directionOf(tester, find.byKey(const Key('email'))),
        TextDirection.rtl,
      );
    });
  });

  group('register', () {
    Future<void> openRegister(WidgetTester tester) async {
      await pumpApp(tester, backend: backend);
      await tester.tap(find.byKey(const Key('to-register')));
      await tester.pumpAndSettle();
    }

    testWidgets('validates name, email and password length', (tester) async {
      await openRegister(tester);

      await fill(tester, 'full-name', 'A');
      await fill(tester, 'email', 'not-an-email');
      await fill(tester, 'password', 'short');
      await tester.tap(find.byKey(const Key('register-button')));
      await tester.pumpAndSettle();

      expect(find.text('Enter 2 to 120 characters'), findsOneWidget);
      expect(find.text('Enter a valid email address'), findsOneWidget);
      expect(find.text('Use 8 to 128 characters'), findsOneWidget);
      expect(backend.requests, isEmpty);
      await expectAccessibleTapTargets(tester);
    });

    testWidgets('professional roles show the demo account note', (
      tester,
    ) async {
      await openRegister(tester);
      const note =
          'Doctor and physiotherapist accounts are demo accounts: '
          'qualifications are not verified.';

      expect(find.text(note), findsNothing);
      await tester.tap(find.byKey(const Key('role-doctor')));
      await tester.pumpAndSettle();
      expect(find.text(note), findsOneWidget);
    });

    testWidgets('creates a physiotherapist account and opens its home', (
      tester,
    ) async {
      backend.on(
        'POST',
        '/auth/register',
        (_) => FakeResponse(
          201,
          tokensJson('a', 'r', role: UserRole.physiotherapist),
        ),
      );
      await openRegister(tester);

      await fill(tester, 'full-name', '  نهى طارق  ');
      await fill(tester, 'email', 'NEW@example.test ');
      await fill(tester, 'password', 'pw-12345678');
      await tester.ensureVisible(find.byKey(const Key('role-physiotherapist')));
      await tester.tap(find.byKey(const Key('role-physiotherapist')));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.byKey(const Key('register-button')));
      await tester.tap(find.byKey(const Key('register-button')));
      await tester.pumpAndSettle();

      expect(backend.calls('/auth/register').single.data, {
        'email': 'NEW@example.test',
        'password': 'pw-12345678',
        'full_name': 'نهى طارق',
        'role': 'physiotherapist',
      });
      expect(find.text('Physiotherapist'), findsOneWidget);
    });

    testWidgets('email already used shows a message', (tester) async {
      backend.on(
        'POST',
        '/auth/register',
        (_) => FakeResponse.error(409, 'email_taken'),
      );
      await openRegister(tester);

      await fill(tester, 'full-name', 'Sara Ali');
      await fill(tester, 'email', 'used@example.test');
      await fill(tester, 'password', 'pw-12345678');
      await tester.ensureVisible(find.byKey(const Key('register-button')));
      await tester.tap(find.byKey(const Key('register-button')));
      await tester.pumpAndSettle();

      expect(
        find.text('An account with this email already exists.'),
        findsOneWidget,
      );
    });
  });

  testWidgets('a saved session opens the home directly; log out returns to '
      'login', (tester) async {
    final storage = MemoryTokenStorage(session('a', 'r'));
    backend.on('POST', '/auth/logout', (_) => const FakeResponse(204));
    await pumpApp(tester, backend: backend, storage: storage);

    expect(find.byKey(const Key('role-chip')), findsOneWidget);

    await tester.tap(find.byKey(const Key('open-profile')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('logout')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('login-button')), findsOneWidget);
    expect(storage.session, isNull);
  });

  group('large text (1.5x) has no overflow', () {
    for (final arabic in [false, true]) {
      final language = arabic ? 'Arabic' : 'English';

      testWidgets('login and register, $language', (tester) async {
        await pumpApp(tester, backend: backend, textScale: 1.5);
        if (arabic) await switchLanguage(tester);
        expect(tester.takeException(), isNull);

        await tester.tap(find.byKey(const Key('to-register')));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('role-doctor')));
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull);
      });

      testWidgets('patient home, $language', (tester) async {
        await pumpApp(
          tester,
          backend: backend,
          storage: MemoryTokenStorage(session('a', 'r')),
          textScale: 1.5,
        );
        if (arabic) await setLanguage(tester, 'ar');

        expect(tester.takeException(), isNull);
        await scrollTo(tester, find.byKey(const Key('patient-profile-button')));
        expect(tester.takeException(), isNull);
        final button = tester.getSize(
          find.byKey(const Key('patient-profile-button')),
        );
        expect(button.height, greaterThanOrEqualTo(56));
        await expectAccessibleTapTargets(tester);
      });
    }
  });
}
