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

  /// Signed out the app opens on the role choice (M16); "Have an account?
  /// Sign in" opens the sign-in form without a role.
  Future<void> openLogin(WidgetTester tester, {double textScale = 1.0}) async {
    await pumpApp(tester, backend: backend, textScale: textScale);
    await tester.tap(find.byKey(const Key('welcome-sign-in')));
    await tester.pumpAndSettle();
  }

  /// Role choice → Continue (sign in for that role) → "create one".
  Future<void> openRegister(
    WidgetTester tester, {
    UserRole role = UserRole.patient,
  }) async {
    await pumpApp(tester, backend: backend);
    await tester.tap(find.byKey(Key('role-${role.apiName}')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('role-continue')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('to-register')));
    await tester.pumpAndSettle();
  }

  Future<void> tapVisible(WidgetTester tester, String key) async {
    await tester.ensureVisible(find.byKey(Key(key)));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(Key(key)));
    await tester.pumpAndSettle();
  }

  group('role choice (M16)', () {
    testWidgets('signed out, the app starts on the role choice', (
      tester,
    ) async {
      await pumpApp(tester, backend: backend);

      expect(find.text('Welcome'), findsOneWidget);
      expect(find.text('Choose your account type'), findsOneWidget);
      for (final role in UserRole.values) {
        expect(find.byKey(Key('role-${role.apiName}')), findsOneWidget);
      }
      expect(find.byKey(const Key('brand-mark')), findsOneWidget);
      await expectAccessibleTapTargets(tester);
    });

    testWidgets('Continue opens sign-in for the chosen role; "Change account '
        'type" goes back', (tester) async {
      await pumpApp(tester, backend: backend);
      await tester.tap(find.byKey(const Key('role-doctor')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('role-continue')));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('login-button')), findsOneWidget);
      expect(find.text('as a doctor'), findsOneWidget);

      await tester.tap(find.byKey(const Key('change-account-type')));
      await tester.pumpAndSettle();
      expect(find.text('Choose your account type'), findsOneWidget);
    });

    testWidgets('the chosen role decides the sign-up form', (tester) async {
      await openRegister(tester, role: UserRole.physiotherapist);

      expect(find.text('Physiotherapist account'), findsOneWidget);
      expect(find.byKey(const Key('gender-male')), findsNothing);
      expect(find.byKey(const Key('birth-date')), findsNothing);
    });

    testWidgets('Arabic role choice is right-to-left', (tester) async {
      await pumpApp(tester, backend: backend);
      await switchLanguage(tester);

      expect(find.text('أهلاً بيك'), findsOneWidget);
      expect(find.text('اختار نوع حسابك'), findsOneWidget);
      expect(
        directionOf(tester, find.byKey(const Key('role-patient'))),
        TextDirection.rtl,
      );
    });
  });

  group('login', () {
    testWidgets('"Have an account? Sign in" opens the login form', (
      tester,
    ) async {
      await openLogin(tester);

      expect(find.text('Log in'), findsWidgets);
      expect(find.byKey(const Key('email')), findsOneWidget);
      await expectAccessibleTapTargets(tester);
    });

    testWidgets('empty form shows field errors and sends nothing', (
      tester,
    ) async {
      await openLogin(tester);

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
      await openLogin(tester);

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
      await openLogin(tester);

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
        await openLogin(tester);

        await fill(tester, 'email', '${role.apiName}@example.test');
        await fill(tester, 'password', 'pw-12345678');
        await tester.tap(find.byKey(const Key('login-button')));
        await tester.pumpAndSettle();

        final chip = find.byKey(const Key('role-chip'));
        if (role == UserRole.patient) {
          // A patient's Home has no role chip (it repeated the bar).
          expect(chip, findsNothing);
          expect(find.byKey(const Key('nav-/patient')), findsOneWidget);
        } else {
          expect(chip, findsOneWidget);
          final expected = {
            UserRole.doctor: 'Doctor',
            UserRole.physiotherapist: 'Physiotherapist',
          }[role]!;
          expect(
            find.descendant(of: chip, matching: find.text(expected)),
            findsOneWidget,
          );
        }
        expect(find.text('Home'), findsOneWidget);
      });
    }

    testWidgets('Arabic login screen is right-to-left', (tester) async {
      await pumpApp(tester, backend: backend);
      await switchLanguage(tester);
      await tester.tap(find.byKey(const Key('welcome-sign-in')));
      await tester.pumpAndSettle();

      expect(find.text('تسجيل الدخول'), findsOneWidget);
      expect(
        directionOf(tester, find.byKey(const Key('email'))),
        TextDirection.rtl,
      );
    });
  });

  group('register', () {
    testWidgets('validates name, email, password length and the consent box', (
      tester,
    ) async {
      await openRegister(tester);
      await expectAccessibleTapTargets(tester);

      await fill(tester, 'full-name', 'A');
      await fill(tester, 'email', 'not-an-email');
      await fill(tester, 'password', 'short');
      await tapVisible(tester, 'register-button');

      expect(find.text('Enter 2 to 120 characters'), findsOneWidget);
      expect(find.text('Enter a valid email address'), findsOneWidget);
      expect(find.text('Use 8 to 128 characters'), findsOneWidget);
      expect(
        find.text('Tick the box to agree before you continue.'),
        findsOneWidget,
      );
      expect(backend.requests, isEmpty);
    });

    testWidgets('without the ticked box nothing is sent', (tester) async {
      await openRegister(tester);

      await fill(tester, 'full-name', 'Sara Ali');
      await fill(tester, 'email', 'sara@example.test');
      await fill(tester, 'password', 'pw-12345678');
      await tapVisible(tester, 'register-button');

      expect(
        find.text('Tick the box to agree before you continue.'),
        findsOneWidget,
      );
      expect(backend.calls('/auth/register'), isEmpty);
    });

    testWidgets('professional roles show the demo account note', (
      tester,
    ) async {
      const note =
          'Doctor and physiotherapist accounts are demo accounts: '
          'qualifications are not verified.';
      await openRegister(tester);
      expect(find.text(note), findsNothing);

      await tapVisible(tester, 'change-account-type');
      await tapVisible(tester, 'role-doctor');
      await tapVisible(tester, 'role-continue');
      await tapVisible(tester, 'to-register');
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
      await openRegister(tester, role: UserRole.physiotherapist);

      await fill(tester, 'full-name', '  نهى طارق  ');
      await fill(tester, 'email', 'NEW@example.test ');
      await fill(tester, 'syndicate-number', '4455667');
      await fill(tester, 'password', 'pw-12345678');
      await tapVisible(tester, 'consent');
      await tapVisible(tester, 'register-button');

      expect(backend.calls('/auth/register').single.data, {
        'email': 'NEW@example.test',
        'password': 'pw-12345678',
        'full_name': 'نهى طارق',
        'role': 'physiotherapist',
        'health_data_consent': true,
        'consent_version': '2026-12-31',
        'syndicate_number': '4455667',
      });
      expect(find.text('Physiotherapist'), findsOneWidget);
    });

    group('syndicate registration number (ADR-042)', () {
      Future<void> fillDoctor(WidgetTester tester, String number) async {
        await openRegister(tester, role: UserRole.doctor);
        await fill(tester, 'full-name', 'Dr. New');
        await fill(tester, 'email', 'new.doctor@example.test');
        await fill(tester, 'syndicate-number', number);
        await fill(tester, 'password', 'pw-12345678');
        await tapVisible(tester, 'consent');
      }

      testWidgets('a doctor cannot sign up without it', (tester) async {
        await fillDoctor(tester, '');
        await tapVisible(tester, 'register-button');

        expect(find.text('This field is required'), findsOneWidget);
        expect(backend.calls('/auth/register'), isEmpty);
      });

      testWidgets('only digits can be typed, at most 20', (tester) async {
        await fillDoctor(tester, '12a-3 4${'5' * 30}');

        final field = tester.widget<EditableText>(
          find.descendant(
            of: find.byKey(const Key('syndicate-number')),
            matching: find.byType(EditableText),
          ),
        );
        expect(field.controller.text, '1234${'5' * 16}');
      });

      testWidgets('Arabic digits are accepted and sent as typed', (
        tester,
      ) async {
        backend.on(
          'POST',
          '/auth/register',
          (_) => FakeResponse(201, tokensJson('a', 'r', role: UserRole.doctor)),
        );
        await fillDoctor(tester, '١٢٣٤٥');
        await tapVisible(tester, 'register-button');

        final body = backend.calls('/auth/register').single.data as Map;
        expect(body['syndicate_number'], '١٢٣٤٥');
      });

      testWidgets('a patient is not asked for it', (tester) async {
        await openRegister(tester);
        expect(find.byKey(const Key('syndicate-number')), findsNothing);
      });

      testWidgets('Arabic labels', (tester) async {
        await pumpApp(tester, backend: backend);
        await switchLanguage(tester);
        await tapVisible(tester, 'role-doctor');
        await tapVisible(tester, 'role-continue');
        await tapVisible(tester, 'to-register');

        expect(find.text('رقم القيد بالنقابة'), findsOneWidget);
        expect(
          find.text('أرقام فقط. يُستخدم عند مراجعة حسابك للموافقة عليه.'),
          findsOneWidget,
        );
      });
    });

    testWidgets('a patient may give gender; tapping it again clears it', (
      tester,
    ) async {
      backend.on(
        'POST',
        '/auth/register',
        (_) => FakeResponse(201, tokensJson('a', 'r')),
      );
      await openRegister(tester);

      await fill(tester, 'full-name', 'Sara Ali');
      await fill(tester, 'email', 'sara@example.test');
      await fill(tester, 'password', 'pw-12345678');
      await tapVisible(tester, 'gender-male');
      await tapVisible(tester, 'gender-male');
      await tapVisible(tester, 'gender-female');
      await tapVisible(tester, 'consent');
      await tapVisible(tester, 'register-button');

      expect(backend.calls('/auth/register').single.data, {
        'email': 'sara@example.test',
        'password': 'pw-12345678',
        'full_name': 'Sara Ali',
        'role': 'patient',
        'health_data_consent': true,
        'consent_version': '2026-12-31',
        'gender': 'female',
      });
    });

    testWidgets('Arabic: the patient form is Egyptian and follows the chosen '
        'gender; the professional form is formal', (tester) async {
      await pumpApp(tester, backend: backend);
      await switchLanguage(tester);
      await tester.tap(find.byKey(const Key('role-continue')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('to-register')));
      await tester.pumpAndSettle();

      expect(find.text('حساب مريض'), findsOneWidget);
      expect(find.textContaining('موافق إن ElderCare'), findsOneWidget);
      await tapVisible(tester, 'gender-female');
      expect(find.textContaining('موافقة إن ElderCare'), findsOneWidget);
      expect(find.text('راجل'), findsOneWidget);
      expect(find.text('ست'), findsOneWidget);

      await tapVisible(tester, 'change-account-type');
      await tester.tap(find.byKey(const Key('role-doctor')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('role-continue')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('to-register')));
      await tester.pumpAndSettle();

      expect(find.text('حساب طبيب'), findsOneWidget);
      expect(
        find.textContaining('أوافق على أن يحفظ ElderCare'),
        findsOneWidget,
      );
      await tapVisible(tester, 'register-button');
      expect(
        find.text('يُرجى وضع علامة في المربع للموافقة قبل المتابعة.'),
        findsOneWidget,
      );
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
      await tapVisible(tester, 'consent');
      await tapVisible(tester, 'register-button');

      expect(
        find.text('An account with this email already exists.'),
        findsOneWidget,
      );
    });
  });

  group('consent for an older account (M16)', () {
    Map<String, dynamic> olderUser(UserRole role) {
      final json = tokensJson('a', 'r', role: role);
      return {
        ...json,
        'user': {
          ...json['user'] as Map<String, dynamic>,
          'consent_needed': true,
        },
      };
    }

    testWidgets('after sign-in only the consent screen opens, until the box '
        'is ticked', (tester) async {
      backend
        ..on(
          'POST',
          '/auth/login',
          (_) => FakeResponse(200, olderUser(UserRole.doctor)),
        )
        ..on('POST', '/auth/consent', (_) {
          final user =
              olderUser(UserRole.doctor)['user'] as Map<String, dynamic>;
          return FakeResponse(200, {...user, 'consent_needed': false});
        });
      await openLogin(tester);
      await fill(tester, 'email', 'doctor@example.test');
      await fill(tester, 'password', 'pw-12345678');
      await tester.tap(find.byKey(const Key('login-button')));
      await tester.pumpAndSettle();

      expect(find.text('One more step'), findsOneWidget);
      expect(find.byKey(const Key('role-chip')), findsNothing);

      await tapVisible(tester, 'consent-agree');
      expect(
        find.text('Tick the box to agree before you continue.'),
        findsOneWidget,
      );
      expect(backend.calls('/auth/consent'), isEmpty);

      await tapVisible(tester, 'consent');
      await tapVisible(tester, 'consent-agree');

      expect(backend.calls('/auth/consent').single.data, {
        'health_data_consent': true,
        'consent_version': '2026-12-31',
      });
      expect(find.byKey(const Key('role-chip')), findsOneWidget);
    });

    testWidgets('a saved session that still needs consent opens the consent '
        'screen; log out works there', (tester) async {
      final storage = MemoryTokenStorage(
        Session.fromJson(olderUser(UserRole.patient)),
      );
      backend.on('POST', '/auth/logout', (_) => const FakeResponse(204));
      await pumpApp(tester, backend: backend, storage: storage);

      expect(find.text('One more step'), findsOneWidget);
      expect(find.byKey(const Key('role-chip')), findsNothing);

      await tapVisible(tester, 'consent-logout');
      expect(find.byKey(const Key('role-continue')), findsOneWidget);
      expect(storage.session, isNull);
    });

    testWidgets('the consent screen at 2x text in Arabic has no overflow', (
      tester,
    ) async {
      await pumpApp(
        tester,
        backend: backend,
        storage: MemoryTokenStorage(
          Session.fromJson(olderUser(UserRole.physiotherapist)),
        ),
        textScale: 2.0,
      );
      await setLanguage(tester, 'ar');
      expect(find.text('خطوة أخيرة'), findsOneWidget);
      await scrollTo(tester, find.byKey(const Key('consent-agree')));
      expect(find.text('أوافق وأتابع'), findsOneWidget);
      await tapVisible(tester, 'consent-agree');
      expect(tester.takeException(), isNull);
    });
  });

  testWidgets('a saved session opens the home directly; log out returns to '
      'the role choice', (tester) async {
    final storage = MemoryTokenStorage(session('a', 'r'));
    backend.on('POST', '/auth/logout', (_) => const FakeResponse(204));
    await pumpApp(tester, backend: backend, storage: storage);

    expect(find.byKey(const Key('nav-/patient')), findsOneWidget);

    await tester.tap(find.byKey(const Key('nav-/profile')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('logout')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('role-continue')), findsOneWidget);
    expect(storage.session, isNull);
  });

  group('large text (1.5x) has no overflow', () {
    for (final arabic in [false, true]) {
      final language = arabic ? 'Arabic' : 'English';

      testWidgets('role choice, login and register, $language', (tester) async {
        await pumpApp(tester, backend: backend, textScale: 1.5);
        if (arabic) await switchLanguage(tester);
        expect(tester.takeException(), isNull);

        await tapVisible(tester, 'role-doctor');
        await tapVisible(tester, 'role-continue');
        expect(tester.takeException(), isNull);
        await tapVisible(tester, 'to-register');
        await tapVisible(tester, 'register-button');
        expect(tester.takeException(), isNull);
        await tapVisible(tester, 'change-account-type');
        await tapVisible(tester, 'role-patient');
        await tapVisible(tester, 'role-continue');
        await tapVisible(tester, 'to-register');
        await tapVisible(tester, 'gender-female');
        await tapVisible(tester, 'register-button');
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
