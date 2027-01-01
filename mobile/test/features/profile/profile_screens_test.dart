import 'package:dio/dio.dart' show RequestOptions;
import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/core/text/bidi.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';

Map<String, dynamic> patientJson({String language = 'en'}) => {
  'user_id': 'u1',
  'email': 'patient@example.test',
  'role': 'patient',
  'full_name': 'Sara Ali',
  'date_of_birth': '1950-03-01',
  'gender': 'female',
  'preferred_language': language,
  'timezone': 'Africa/Cairo',
  'emergency_contact': {
    'name': 'Omar Ali',
    'phone': '+20 000 000 0101',
    'relationship': 'son',
  },
};

Map<String, dynamic> providerJson(UserRole role, {bool completed = false}) => {
  'user_id': 'u1',
  'email': '${role.apiName}@example.test',
  'role': role.apiName,
  'full_name': 'Ahmed Kamal',
  'specialty': completed ? 'geriatrics' : null,
  'demo_institution': completed ? 'Demo Clinic' : null,
  'is_demo_account': true,
  'profile_completed': completed,
};

/// A backend that keeps one profile and applies PATCH bodies to it.
FakeBackend profileBackend(Map<String, dynamic> profile) {
  final backend = FakeBackend();
  backend.on('GET', '/profiles/me', (_) => FakeResponse(200, profile));
  FakeResponse patch(RequestOptions r) {
    profile.addAll((r.data as Map).cast<String, dynamic>());
    if (profile['role'] != 'patient') {
      profile['profile_completed'] =
          (profile['full_name'] as String).trim().isNotEmpty &&
          profile['specialty'] != null &&
          profile['demo_institution'] != null;
    }
    return FakeResponse(200, profile);
  }

  backend.on('PATCH', '/profiles/me/patient', patch);
  backend.on('PATCH', '/profiles/me/provider', patch);
  return backend;
}

void main() {
  Future<void> openProfile(WidgetTester tester) async {
    await tester.tap(find.byKey(const Key('nav-/profile')));
    await tester.pumpAndSettle();
  }

  /// Scrolls until the widget is built and visible (lists build lazily), then taps.
  Future<void> tapVisible(WidgetTester tester, String key) async {
    final target = find.byKey(Key(key));
    if (target.evaluate().isEmpty) {
      await tester.scrollUntilVisible(
        target,
        200,
        scrollable: find.byType(Scrollable).first,
      );
    }
    await tester.ensureVisible(target);
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(Key(key)));
    await tester.pumpAndSettle();
  }

  Future<void> chooseFromDropdown(
    WidgetTester tester,
    String key,
    String item,
  ) async {
    await tapVisible(tester, key);
    await tester.tap(find.text(item).last);
    await tester.pumpAndSettle();
  }

  group('patient', () {
    testWidgets('home greets by name; profile shows the details', (
      tester,
    ) async {
      final backend = profileBackend(patientJson());
      await pumpApp(
        tester,
        backend: backend,
        storage: MemoryTokenStorage(session('a', 'r')),
      );

      expect(
        find.textContaining(', Mrs. ${isolatedPart('Sara')}'),
        findsOneWidget,
      );
      expect(find.byKey(const Key('demo-badge')), findsNothing);

      await openProfile(tester);
      expect(find.text('patient@example.test'), findsOneWidget);
      expect(find.text('March 1, 1950'), findsOneWidget);
      expect(find.text('Female'), findsOneWidget);
      expect(find.text('Africa/Cairo'), findsOneWidget);
      expect(find.text('Omar Ali · +20 000 000 0101 · son'), findsOneWidget);
      await expectAccessibleTapTargets(tester);
    });

    testWidgets('M16: the person card uses the title, and settings come in '
        '"Display and voice" then "Account"', (tester) async {
      await pumpApp(
        tester,
        backend: profileBackend(patientJson()),
        storage: MemoryTokenStorage(session('a', 'r')),
      );
      await openProfile(tester);

      expect(
        tester.widget<Text>(find.byKey(const Key('person-name'))).data,
        'Mrs. ${isolatedPart('Sara Ali')}',
      );
      await tester.scrollUntilVisible(
        find.text('Account'),
        200,
        scrollable: find.byType(Scrollable).first,
      );
      expect(
        tester.getTopLeft(find.text('Display and voice')).dy,
        lessThan(tester.getTopLeft(find.text('Account')).dy),
      );
    });

    testWidgets('M16: the person card of a doctor says Dr.', (tester) async {
      await pumpApp(
        tester,
        backend: profileBackend(providerJson(UserRole.doctor, completed: true)),
        storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
      );
      await openProfile(tester);
      expect(
        tester.widget<Text>(find.byKey(const Key('person-name'))).data,
        'Dr. ${isolatedPart('Ahmed Kamal')}',
      );
    });

    testWidgets('M16: Arabic person card: أ/ for the patient', (tester) async {
      await pumpApp(
        tester,
        backend: profileBackend(patientJson(language: 'ar')),
        storage: MemoryTokenStorage(session('a', 'r')),
      );
      await openProfile(tester);
      expect(
        tester.widget<Text>(find.byKey(const Key('person-name'))).data,
        'أ/ ${isolatedPart('Sara Ali')}',
      );
    });

    testWidgets('the saved language is applied after sign-in', (tester) async {
      await pumpApp(
        tester,
        backend: profileBackend(patientJson(language: 'ar')),
        storage: MemoryTokenStorage(session('a', 'r')),
      );

      expect(
        find.textContaining('يا أ/ ${isolatedPart('Sara')}'),
        findsOneWidget,
      );
      expect(
        directionOf(tester, find.byKey(const Key('greeting'))),
        TextDirection.rtl,
      );
    });

    testWidgets('edit sends every field and switches the app language', (
      tester,
    ) async {
      final backend = profileBackend(patientJson());
      await pumpApp(
        tester,
        backend: backend,
        storage: MemoryTokenStorage(session('a', 'r')),
      );
      await openProfile(tester);
      await tapVisible(tester, 'edit-profile');

      await tester.enterText(find.byKey(const Key('full-name')), ' Sara M. ');
      await tapVisible(tester, 'gender-none');
      await tapVisible(tester, 'language-ar');
      await chooseFromDropdown(tester, 'timezone', 'Asia/Riyadh');
      await tester.enterText(find.byKey(const Key('contact-relationship')), '');
      await tapVisible(tester, 'save-profile');

      expect(backend.calls('/profiles/me/patient').single.data, {
        'full_name': 'Sara M.',
        'date_of_birth': '1950-03-01',
        'gender': null,
        'preferred_language': 'ar',
        'timezone': 'Asia/Riyadh',
        'emergency_contact': {
          'name': 'Omar Ali',
          'phone': '+20 000 000 0101',
          'relationship': null,
        },
      });
      // Back on the profile, now in Arabic.
      expect(find.text('الملف الشخصي'), findsWidgets);
      expect(find.text('Asia/Riyadh'), findsOneWidget);
    });

    testWidgets('emptying the contact fields removes the contact', (
      tester,
    ) async {
      final backend = profileBackend(patientJson());
      await pumpApp(
        tester,
        backend: backend,
        storage: MemoryTokenStorage(session('a', 'r')),
      );
      await openProfile(tester);
      await tapVisible(tester, 'edit-profile');

      for (final key in [
        'contact-name',
        'contact-phone',
        'contact-relationship',
      ]) {
        await scrollTo(tester, find.byKey(Key(key)));
        await tester.enterText(find.byKey(Key(key)), '');
      }
      await tapVisible(tester, 'save-profile');

      final sent = backend.calls('/profiles/me/patient').single.data as Map;
      expect(sent['emergency_contact'], isNull);
    });

    testWidgets('a contact needs both name and phone, and a valid phone', (
      tester,
    ) async {
      final backend = profileBackend(patientJson());
      await pumpApp(
        tester,
        backend: backend,
        storage: MemoryTokenStorage(session('a', 'r')),
      );
      await openProfile(tester);
      await tapVisible(tester, 'edit-profile');

      await tester.enterText(find.byKey(const Key('contact-phone')), '');
      await tapVisible(tester, 'save-profile');
      expect(
        find.text('Enter both the name and the phone number'),
        findsOneWidget,
      );

      await tester.enterText(find.byKey(const Key('contact-phone')), 'abc');
      await tapVisible(tester, 'save-profile');
      expect(
        find.text('Enter 6 to 20 digits, spaces or dashes'),
        findsOneWidget,
      );
      expect(backend.calls('/profiles/me/patient'), isEmpty);
    });

    testWidgets('a server validation error is shown on the form', (
      tester,
    ) async {
      final backend = profileBackend(patientJson());
      backend.on(
        'PATCH',
        '/profiles/me/patient',
        (_) => FakeResponse.error(422, 'validation_error'),
      );
      await pumpApp(
        tester,
        backend: backend,
        storage: MemoryTokenStorage(session('a', 'r')),
      );
      await openProfile(tester);
      await tapVisible(tester, 'edit-profile');
      await tapVisible(tester, 'save-profile');

      expect(
        find.text(
          'Some information is not valid. Check the fields and try again.',
        ),
        findsOneWidget,
      );
    });
  });

  group('doctor and physiotherapist', () {
    testWidgets('incomplete profile: demo badge and notice; completing it '
        'removes the notice', (tester) async {
      final backend = profileBackend(providerJson(UserRole.doctor));
      await pumpApp(
        tester,
        backend: backend,
        storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
      );

      expect(find.byKey(const Key('demo-badge')), findsOneWidget);
      expect(find.byKey(const Key('profile-incomplete')), findsOneWidget);

      await tapVisible(tester, 'complete-profile');
      await chooseFromDropdown(tester, 'specialty', 'Geriatrics');
      await tester.enterText(
        find.byKey(const Key('institution')),
        'Demo Clinic',
      );
      await tapVisible(tester, 'save-profile');

      expect(backend.calls('/profiles/me/provider').single.data, {
        'full_name': 'Ahmed Kamal',
        'specialty': 'geriatrics',
        'demo_institution': 'Demo Clinic',
      });
      expect(find.byKey(const Key('profile-incomplete')), findsNothing);
      expect(find.byKey(const Key('demo-badge')), findsOneWidget);
    });

    testWidgets('physiotherapists get their own specialty list', (
      tester,
    ) async {
      await pumpApp(
        tester,
        backend: profileBackend(providerJson(UserRole.physiotherapist)),
        storage: MemoryTokenStorage(
          session('a', 'r', role: UserRole.physiotherapist),
        ),
      );
      await tapVisible(tester, 'complete-profile');
      await tapVisible(tester, 'specialty');

      expect(find.text('Sports'), findsWidgets);
      expect(find.text('Cardiopulmonary'), findsWidgets);
      expect(find.text('Cardiology'), findsNothing);
    });

    testWidgets('specialty labels are translated', (tester) async {
      await pumpApp(
        tester,
        backend: profileBackend(providerJson(UserRole.doctor, completed: true)),
        storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
      );
      await openProfile(tester);
      expect(find.text('Geriatrics'), findsOneWidget);

      await switchLanguage(tester);
      expect(find.text('طب المسنين'), findsOneWidget);
      expect(find.text('حساب تجريبي'), findsOneWidget);
    });
  });

  group('account', () {
    Future<FakeBackend> openAccount(WidgetTester tester) async {
      final backend = profileBackend(patientJson());
      await pumpApp(
        tester,
        backend: backend,
        storage: MemoryTokenStorage(session('a', 'r')),
      );
      await openProfile(tester);
      return backend;
    }

    testWidgets('password change: repeat must match; wrong current password '
        'is reported; success keeps the user signed in', (tester) async {
      final backend = await openAccount(tester);
      var answer = FakeResponse.error(400, 'wrong_password');
      backend.on('POST', '/auth/change-password', (_) => answer);
      await tapVisible(tester, 'change-password');

      await tester.enterText(find.byKey(const Key('current-password')), 'old');
      await tester.enterText(
        find.byKey(const Key('new-password')),
        'new-password-1',
      );
      await tester.enterText(
        find.byKey(const Key('repeat-password')),
        'different',
      );
      await tapVisible(tester, 'save-password');
      expect(find.text('The passwords do not match'), findsOneWidget);
      expect(backend.calls('/auth/change-password'), isEmpty);

      await tester.enterText(
        find.byKey(const Key('repeat-password')),
        'new-password-1',
      );
      await tapVisible(tester, 'save-password');
      expect(find.text('The password is incorrect.'), findsOneWidget);

      answer = FakeResponse(200, tokensJson('a2', 'r2'));
      await tapVisible(tester, 'save-password');
      expect(
        find.text(
          'Password changed. You were signed out on your other devices.',
        ),
        findsOneWidget,
      );
      expect(find.byKey(const Key('logout')), findsOneWidget);
    });

    testWidgets('password change: an easy password is refused on the phone; '
        'the server\'s weak_password gets the same message', (tester) async {
      final backend = await openAccount(tester);
      backend.on(
        'POST',
        '/auth/change-password',
        (_) => FakeResponse.error(422, 'weak_password'),
      );
      await tapVisible(tester, 'change-password');
      const easy = 'This password is easy to guess. Try something else';

      await tester.enterText(find.byKey(const Key('current-password')), 'old');
      for (final field in ['new-password', 'repeat-password']) {
        await tester.enterText(find.byKey(Key(field)), '12345678');
      }
      await tapVisible(tester, 'save-password');
      expect(find.text(easy), findsOneWidget);
      expect(backend.calls('/auth/change-password'), isEmpty);

      // One the phone accepts but the server refuses (the lists may differ).
      for (final field in ['new-password', 'repeat-password']) {
        await tester.enterText(find.byKey(Key(field)), 'new-password-1');
      }
      await tapVisible(tester, 'save-password');
      expect(backend.calls('/auth/change-password'), hasLength(1));
      expect(find.text(easy), findsOneWidget);
    });

    testWidgets('deactivation explains the effect, asks to confirm, then '
        'returns to the first screen', (tester) async {
      final backend = await openAccount(tester);
      backend.on('POST', '/account/deactivate', (_) => const FakeResponse(204));
      await tapVisible(tester, 'deactivate');

      expect(find.textContaining('nothing is deleted'), findsOneWidget);
      await tester.enterText(
        find.byKey(const Key('deactivate-password')),
        'my-password',
      );

      await tapVisible(tester, 'deactivate-submit');
      await tapVisible(tester, 'deactivate-cancel');
      expect(backend.calls('/account/deactivate'), isEmpty);

      await tapVisible(tester, 'deactivate-submit');
      await tapVisible(tester, 'deactivate-confirm');

      expect(backend.calls('/account/deactivate').single.data, {
        'password': 'my-password',
      });
      expect(find.byKey(const Key('role-continue')), findsOneWidget);
    });

    testWidgets('deactivation with a wrong password stays on the screen', (
      tester,
    ) async {
      final backend = await openAccount(tester);
      backend.on(
        'POST',
        '/account/deactivate',
        (_) => FakeResponse.error(400, 'wrong_password'),
      );
      await tapVisible(tester, 'deactivate');
      await tester.enterText(
        find.byKey(const Key('deactivate-password')),
        'nope',
      );
      await tapVisible(tester, 'deactivate-submit');
      await tapVisible(tester, 'deactivate-confirm');

      expect(find.text('The password is incorrect.'), findsOneWidget);
      expect(find.byKey(const Key('deactivate-submit')), findsOneWidget);
    });

    testWidgets('if the profile cannot load, retry is offered and logout '
        'still works', (tester) async {
      final backend = FakeBackend(); // no profile handler: 404
      backend.on('POST', '/auth/logout', (_) => const FakeResponse(204));
      await pumpApp(
        tester,
        backend: backend,
        storage: MemoryTokenStorage(session('a', 'r')),
      );
      await openProfile(tester);

      expect(find.text('Try again'), findsOneWidget);
      await tapVisible(tester, 'logout');
      expect(find.byKey(const Key('role-continue')), findsOneWidget);
    });
  });

  testWidgets('switching users in one session: the next user never sees the '
      "previous user's profile, and the patient's language is applied", (
    tester,
  ) async {
    // Found on the emulator: after a doctor logged out and a patient logged
    // in, the old profile was kept as the "previous value".
    final doctor = providerJson(UserRole.doctor, completed: true);
    final patient = patientJson(language: 'ar');
    final backend = FakeBackend();
    backend.on('POST', '/auth/login', (r) {
      final isDoctor = (r.data as Map)['email'] == 'doc@example.test';
      return isDoctor
          ? FakeResponse(200, tokensJson('doc', 'r1', role: UserRole.doctor))
          : FakeResponse(200, tokensJson('pat', 'r2'));
    });
    backend.on('POST', '/auth/logout', (_) => const FakeResponse(204));
    backend.on('GET', '/profiles/me', (r) async {
      // Slow answer, so the loading state is visible.
      await Future<void>.delayed(const Duration(milliseconds: 300));
      return FakeResponse(200, bearer(r) == 'doc' ? doctor : patient);
    });
    Future<void> login(String email) async {
      // Signed out the app opens on the role choice (M16).
      await tester.tap(find.byKey(const Key('welcome-sign-in')));
      await tester.pumpAndSettle();
      await tester.enterText(find.byKey(const Key('email')), email);
      await tester.enterText(find.byKey(const Key('password')), 'pw-12345678');
      await tester.tap(find.byKey(const Key('login-button')));
    }

    await pumpApp(tester, backend: backend);
    await login('doc@example.test');
    await tester.pumpAndSettle();
    expect(
      find.textContaining(', Dr. ${isolatedPart('Ahmed')}'),
      findsOneWidget,
    );

    await openProfile(tester);
    await tapVisible(tester, 'logout');
    await login('pat@example.test');
    await tester.pump(const Duration(milliseconds: 100)); // profile loading

    expect(find.textContaining('Ahmed Kamal'), findsNothing);
    expect(find.byKey(const Key('demo-badge')), findsNothing);

    await tester.pumpAndSettle();
    expect(
      find.textContaining('يا أ/ ${isolatedPart('Sara')}'),
      findsOneWidget,
    );
  });

  group('save button wording (Arabic)', () {
    // «حفظ» looks underlined in Cairo, so patients see «سجّل» / «سجّلي»;
    // doctors and physiotherapists keep «حفظ».
    testWidgets('a patient (female) sees سجّلي', (tester) async {
      await pumpApp(
        tester,
        backend: profileBackend(patientJson(language: 'ar')),
        storage: MemoryTokenStorage(session('a', 'r')),
      );
      await openProfile(tester);
      await tapVisible(tester, 'edit-profile');
      await tester.scrollUntilVisible(
        find.byKey(const Key('save-profile')),
        200,
        scrollable: find.byType(Scrollable).first,
      );
      expect(
        find.descendant(
          of: find.byKey(const Key('save-profile')),
          matching: find.text('سجّلي'),
        ),
        findsOneWidget,
      );
    });

    testWidgets('a doctor sees حفظ', (tester) async {
      await pumpApp(
        tester,
        backend: profileBackend(providerJson(UserRole.doctor)),
        storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
      );
      await setLanguage(tester, 'ar');
      await tapVisible(tester, 'complete-profile');
      await tester.scrollUntilVisible(
        find.byKey(const Key('save-profile')),
        200,
        scrollable: find.byType(Scrollable).first,
      );
      expect(
        find.descendant(
          of: find.byKey(const Key('save-profile')),
          matching: find.text('حفظ'),
        ),
        findsOneWidget,
      );
    });
  });

  group('large text (1.5x) has no overflow', () {
    for (final language in ['en', 'ar']) {
      testWidgets('patient profile and edit form, $language', (tester) async {
        await pumpApp(
          tester,
          backend: profileBackend(patientJson(language: language)),
          storage: MemoryTokenStorage(session('a', 'r')),
          textScale: 1.5,
        );
        await openProfile(tester);
        expect(tester.takeException(), isNull);
        await tapVisible(tester, 'edit-profile');
        expect(tester.takeException(), isNull);
        await expectAccessibleTapTargets(tester);
      });

      testWidgets('doctor home and profile, $language', (tester) async {
        await pumpApp(
          tester,
          backend: profileBackend(providerJson(UserRole.doctor)),
          storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
          textScale: 1.5,
        );
        if (language == 'ar') await setLanguage(tester, 'ar');
        expect(tester.takeException(), isNull);
        await openProfile(tester);
        expect(tester.takeException(), isNull);
      });
    }
  });
}
