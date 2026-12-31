import 'dart:io';

import 'package:eldercare/core/api/api_client.dart';
import 'package:eldercare/core/api/api_error.dart';
import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/features/auth/auth_controller.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/fake_backend.dart';

void main() {
  late FakeBackend backend;
  late FakeDocumentFiles files;

  setUp(() {
    backend = FakeBackend();
    files = FakeDocumentFiles();
  });

  Future<ProviderContainer> start(MemoryTokenStorage storage) async {
    final container = ProviderContainer(
      overrides: fakeServer(backend, storage, documentFiles: files),
    );
    addTearDown(container.dispose);
    container.read(authControllerProvider); // starts restoring
    await pumpEventQueue();
    return container;
  }

  AuthController controller(ProviderContainer c) =>
      c.read(authControllerProvider.notifier);

  test('starts signed out when nothing is saved', () async {
    final c = await start(MemoryTokenStorage());

    expect(c.read(authControllerProvider), isA<SignedOut>());
  });

  test('restores a saved session without calling the server', () async {
    final c = await start(
      MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
    );

    final state = c.read(authControllerProvider);
    expect(state, isA<SignedIn>());
    expect((state as SignedIn).user.role, UserRole.doctor);
    expect(backend.requests, isEmpty);
  });

  test('login saves the tokens and signs in', () async {
    final storage = MemoryTokenStorage();
    backend.on(
      'POST',
      '/auth/login',
      (_) => FakeResponse(
        200,
        tokensJson('a', 'r', role: UserRole.physiotherapist),
      ),
    );
    final c = await start(storage);

    await controller(c).login('physio@example.test', 'pw-12345678');

    expect(
      (c.read(authControllerProvider) as SignedIn).user.role,
      UserRole.physiotherapist,
    );
    expect(storage.session?.refreshToken, 'r');
    expect(backend.calls('/auth/login').single.data, {
      'email': 'physio@example.test',
      'password': 'pw-12345678',
    });
  });

  test(
    'wrong password: ApiError invalid_credentials, still signed out',
    () async {
      backend.on(
        'POST',
        '/auth/login',
        (_) => FakeResponse.error(401, 'invalid_credentials'),
      );
      final c = await start(MemoryTokenStorage());

      await expectLater(
        controller(c).login('x@example.test', 'wrong-pass'),
        throwsA(
          isA<ApiError>().having((e) => e.code, 'code', 'invalid_credentials'),
        ),
      );
      expect(c.read(authControllerProvider), isA<SignedOut>());
      expect(backend.calls('/auth/refresh'), isEmpty);
    },
  );

  test('register sends full name and role', () async {
    backend.on(
      'POST',
      '/auth/register',
      (_) => FakeResponse(201, tokensJson('a', 'r')),
    );
    final c = await start(MemoryTokenStorage());

    await controller(c).register(
      email: 'new@example.test',
      password: 'pw-12345678',
      fullName: 'سارة علي',
      role: UserRole.patient,
    );

    expect(c.read(authControllerProvider), isA<SignedIn>());
    expect(backend.calls('/auth/register').single.data, {
      'email': 'new@example.test',
      'password': 'pw-12345678',
      'full_name': 'سارة علي',
      'role': 'patient',
      'health_data_consent': true,
      'consent_version': '2026-12-31',
    });
  });

  test(
    'a patient sign-up sends gender and birth date as a plain date',
    () async {
      backend.on(
        'POST',
        '/auth/register',
        (_) => FakeResponse(201, tokensJson('a', 'r')),
      );
      final c = await start(MemoryTokenStorage());

      await controller(c).register(
        email: 'new@example.test',
        password: 'pw-12345678',
        fullName: 'Sara Ali',
        role: UserRole.patient,
        gender: 'female',
        dateOfBirth: DateTime(1954, 3, 12),
      );

      final body = backend.calls('/auth/register').single.data as Map;
      expect(body['gender'], 'female');
      expect(body['date_of_birth'], '1954-03-12');
    },
  );

  test(
    'accepting the consent saves the updated user with the same tokens',
    () async {
      final older = tokensJson('a', 'r');
      final storage = MemoryTokenStorage(
        Session.fromJson({
          ...older,
          'user': {
            ...older['user'] as Map<String, dynamic>,
            'consent_needed': true,
          },
        }),
      );
      backend.on(
        'POST',
        '/auth/consent',
        (_) => FakeResponse(200, {
          ...older['user'] as Map<String, dynamic>,
          'consent_needed': false,
        }),
      );
      final c = await start(storage);
      expect(
        (c.read(authControllerProvider) as SignedIn).user.consentNeeded,
        isTrue,
      );

      await controller(c).acceptConsent();

      final state = c.read(authControllerProvider) as SignedIn;
      expect(state.user.consentNeeded, isFalse);
      expect(storage.session!.user.consentNeeded, isFalse);
      expect(storage.session!.accessToken, 'a');
      expect(storage.session!.refreshToken, 'r');
    },
  );

  test('logout forgets the tokens and revokes the refresh token', () async {
    final storage = MemoryTokenStorage(session('a', 'r'));
    backend.on('POST', '/auth/logout', (_) => const FakeResponse(204));
    final c = await start(storage);

    await controller(c).logout();
    await pumpEventQueue();

    expect(c.read(authControllerProvider), isA<SignedOut>());
    expect(storage.session, isNull);
    expect(backend.calls('/auth/logout').single.data, {'refresh_token': 'r'});
  });

  test('logout works offline', () async {
    final storage = MemoryTokenStorage(session('a', 'r'));
    // No handler for /auth/logout: the fake answers 404; errors are ignored.
    final c = await start(storage);

    await controller(c).logout();
    await pumpEventQueue();

    expect(c.read(authControllerProvider), isA<SignedOut>());
    expect(storage.session, isNull);
  });

  test('password change keeps this session with the new tokens', () async {
    final storage = MemoryTokenStorage(session('a', 'r'));
    backend.on(
      'POST',
      '/auth/change-password',
      (_) => FakeResponse(200, tokensJson('a2', 'r2')),
    );
    final c = await start(storage);

    await controller(c).changePassword('old-password', 'new-password');

    expect(c.read(authControllerProvider), isA<SignedIn>());
    expect(storage.session?.accessToken, 'a2');
    final sent = backend.calls('/auth/change-password').single;
    expect(bearer(sent), 'a');
    expect(sent.data, {
      'current_password': 'old-password',
      'new_password': 'new-password',
    });
  });

  test('deactivation signs out and deletes the tokens', () async {
    final storage = MemoryTokenStorage(session('a', 'r'));
    backend.on('POST', '/account/deactivate', (_) => const FakeResponse(204));
    final c = await start(storage);

    await controller(c).deactivate('my-password');

    expect(c.read(authControllerProvider), isA<SignedOut>());
    expect(storage.session, isNull);
  });

  test('deactivation with a wrong password keeps the user signed in', () async {
    final storage = MemoryTokenStorage(session('a', 'r'));
    backend.on(
      'POST',
      '/account/deactivate',
      (_) => FakeResponse.error(400, 'wrong_password'),
    );
    final c = await start(storage);

    await expectLater(
      controller(c).deactivate('nope'),
      throwsA(isA<ApiError>().having((e) => e.code, 'code', 'wrong_password')),
    );
    expect(c.read(authControllerProvider), isA<SignedIn>());
    expect(storage.session, isNotNull);
  });

  group('downloaded documents are deleted', () {
    Future<File> leftover() async {
      final file = File('${(await files.folder()).path}/old.pdf');
      return file..writeAsBytesSync([1, 2, 3]);
    }

    test('at app start', () async {
      final c = await start(MemoryTokenStorage(session('a', 'r')));
      expect(c.read(authControllerProvider), isA<SignedIn>());
      expect(files.cleared, 1);
    });

    test('on logout', () async {
      final c = await start(MemoryTokenStorage(session('a', 'r')));
      final file = await leftover();

      await controller(c).logout();

      expect(file.existsSync(), isFalse);
    });

    test('on deactivation', () async {
      backend.on('POST', '/account/deactivate', (_) => const FakeResponse(204));
      final c = await start(MemoryTokenStorage(session('a', 'r')));
      final file = await leftover();

      await controller(c).deactivate('my-password');

      expect(file.existsSync(), isFalse);
    });

    test('when the session expires (refresh refused)', () async {
      backend.on(
        'GET',
        '/profiles/me',
        (_) => FakeResponse.error(401, 'invalid_token'),
      );
      backend.on(
        'POST',
        '/auth/refresh',
        (_) => FakeResponse.error(401, 'invalid_refresh_token'),
      );
      final c = await start(MemoryTokenStorage(session('a', 'r')));
      final file = await leftover();

      await expectLater(
        c.read(dioProvider).get<void>('/profiles/me'),
        throwsA(anything),
      );
      await pumpEventQueue();

      expect(c.read(authControllerProvider), isA<SignedOut>());
      expect(file.existsSync(), isFalse);
    });
  });

  test('a refused refresh sends the user back to signed out', () async {
    final storage = MemoryTokenStorage(session('a', 'r'));
    backend.on(
      'POST',
      '/auth/change-password',
      (_) => FakeResponse.error(401, 'invalid_token'),
    );
    backend.on(
      'POST',
      '/auth/refresh',
      (_) => FakeResponse.error(401, 'invalid_refresh_token'),
    );
    final c = await start(storage);

    await expectLater(
      controller(c).changePassword('old-password', 'new-password'),
      throwsA(isA<ApiError>()),
    );
    expect(c.read(authControllerProvider), isA<SignedOut>());
  });
}
