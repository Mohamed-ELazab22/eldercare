import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:eldercare/core/l10n/language_store.dart';
import 'package:eldercare/core/l10n/locale_provider.dart';
import 'package:eldercare/core/text/bidi.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';

/// A server that cannot be reached at all (no network, server down).
class UnreachableBackend extends FakeBackend {
  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    requests.add(options);
    throw DioException.connectionError(
      requestOptions: options,
      reason: 'offline',
    );
  }
}

Map<String, dynamic> patientProfile(String language) => {
  'user_id': 'u1',
  'email': 'patient@example.test',
  'role': 'patient',
  'full_name': 'Sara Ali',
  'date_of_birth': '1950-03-01',
  'gender': 'female',
  'preferred_language': language,
  'timezone': 'Africa/Cairo',
  'emergency_contact': null,
};

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('SecureLanguageStore', () {
    tearDown(() => FlutterSecureStorage.setMockInitialValues({}));

    test('saves and reads back the language', () async {
      FlutterSecureStorage.setMockInitialValues({});
      final store = SecureLanguageStore();

      expect(await store.read(), isNull);
      await store.save('ar');
      expect(await store.read(), 'ar');
      expect(await loadSavedLocale(store), const Locale('ar'));
    });

    test('an unknown saved value counts as none', () async {
      FlutterSecureStorage.setMockInitialValues({'app_language': 'fr'});

      expect(await SecureLanguageStore().read(), isNull);
      expect(await loadSavedLocale(SecureLanguageStore()), isNull);
    });
  });

  group('localeProvider', () {
    test('starts from the saved language and saves every change', () {
      final store = MemoryLanguageStore('ar');
      final container = ProviderContainer(
        overrides: [
          languageStoreProvider.overrideWithValue(store),
          savedLocaleProvider.overrideWithValue(const Locale('ar')),
        ],
      );
      addTearDown(container.dispose);

      expect(container.read(localeProvider), const Locale('ar'));

      container.read(localeProvider.notifier).setLocale(const Locale('en'));
      expect(container.read(localeProvider), const Locale('en'));
      expect(store.code, 'en');
    });

    test('nothing saved: follows the phone (null)', () {
      final container = ProviderContainer(
        overrides: [
          languageStoreProvider.overrideWithValue(MemoryLanguageStore()),
        ],
      );
      addTearDown(container.dispose);

      expect(container.read(localeProvider), isNull);
    });
  });

  group('the app', () {
    // Found on the Redmi in M4: with the server unreachable, the profile could
    // not load and the app fell back to the phone's language (English).
    testWidgets('server unreachable: opens in the saved language', (
      tester,
    ) async {
      final backend = UnreachableBackend();
      await pumpApp(
        tester,
        backend: backend,
        storage: MemoryTokenStorage(session('a', 'r')),
        languageStore: MemoryLanguageStore('ar'),
      );

      expect(backend.calls('/profiles/me'), isNotEmpty); // it really tried
      expect(find.text('الرئيسية'), findsOneWidget);
      expect(find.text('Home'), findsNothing);
      expect(directionOf(tester, find.text('الرئيسية')), TextDirection.rtl);
    });

    testWidgets('server reachable: the profile language wins and is saved', (
      tester,
    ) async {
      final store = MemoryLanguageStore('ar');
      final backend = FakeBackend()
        ..on(
          'GET',
          '/profiles/me',
          (_) => FakeResponse(200, patientProfile('en')),
        );
      await pumpApp(
        tester,
        backend: backend,
        storage: MemoryTokenStorage(session('a', 'r')),
        languageStore: store,
      );

      expect(
        find.textContaining(', Mrs. ${isolatedPart('Sara')}'),
        findsOneWidget,
      );
      expect(store.code, 'en');
    });

    testWidgets('signed out: the first screen uses the saved language, and '
        'the language button saves the new choice', (tester) async {
      final store = MemoryLanguageStore('ar');
      await pumpApp(tester, backend: FakeBackend(), languageStore: store);

      expect(find.text('أهلاً بيك'), findsOneWidget);

      await switchLanguage(tester);
      expect(find.text('Welcome'), findsOneWidget);
      expect(store.code, 'en');
    });

    testWidgets('logout keeps the saved language', (tester) async {
      final store = MemoryLanguageStore();
      final backend = FakeBackend()
        ..on(
          'GET',
          '/profiles/me',
          (_) => FakeResponse(200, patientProfile('ar')),
        )
        ..on('POST', '/auth/logout', (_) => const FakeResponse(204));
      await pumpApp(
        tester,
        backend: backend,
        storage: MemoryTokenStorage(session('a', 'r')),
        languageStore: store,
      );
      expect(store.code, 'ar');

      await tester.tap(find.byKey(const Key('nav-/profile')));
      await tester.pumpAndSettle();
      await tester.scrollUntilVisible(
        find.byKey(const Key('logout')),
        200,
        scrollable: find.byType(Scrollable).first,
      );
      await tester.ensureVisible(find.byKey(const Key('logout')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('logout')));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('role-continue')), findsOneWidget);
      expect(find.text('أهلاً بيك'), findsOneWidget);
      expect(store.code, 'ar');
    });
  });
}
