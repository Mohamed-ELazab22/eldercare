import 'package:eldercare/core/time/clock.dart';
import 'package:eldercare/features/assistant/assistant_settings.dart';
import 'package:eldercare/features/medications/device_settings.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';
import '../../support/medications_fixtures.dart';
import '../../support/records_fixtures.dart' show items;

/// Friday 18 December 2026, 11:00 in Cairo (09:00 UTC).
final _now = DateTime.utc(2026, 12, 18, 9);

FakeBackend _backend(String language) => FakeBackend()
  ..on(
    'GET',
    '/profiles/me',
    (_) => FakeResponse(200, {
      ...patientProfileJson(),
      'preferred_language': language,
    }),
  )
  ..on('GET', '/patients/u1/medications', (_) => FakeResponse(200, items([])))
  ..on('GET', '/personal-reminders', (_) => FakeResponse(200, items([])))
  ..on(
    'GET',
    '/me/occurrences',
    (_) => FakeResponse(200, occurrenceListJson([])),
  );

Future<void> _open(
  WidgetTester tester, {
  required FakeLocalReminders local,
  required MemoryAssistantSettingsStore store,
  FakeDeviceSettings? device,
  String language = 'en',
  double textScale = 1.0,
}) => pumpApp(
  tester,
  backend: _backend(language),
  storage: MemoryTokenStorage(session('a', 'r')),
  reminders: local,
  assistantStore: store,
  device: device,
  languageStore: MemoryLanguageStore(language),
  textScale: textScale,
  overrides: [clockProvider.overrideWithValue(() => _now)],
);

/// First launch after the larger-text question, not yet asked.
MemoryAssistantSettingsStore _firstLaunch() => MemoryAssistantSettingsStore(
  const AssistantSettings(largerTextAsked: true, noorIntroduced: true),
);

void main() {
  group('first launch: notifications and exact alarms', () {
    testWidgets('missing: explained; Allow asks Android for both', (
      tester,
    ) async {
      final local = FakeLocalReminders()
        ..notificationsAllowed = false
        ..exactAllowed = false;
      final store = _firstLaunch();
      await _open(tester, local: local, store: store);

      expect(find.byKey(const Key('permission-question')), findsOneWidget);
      expect(find.text('So we can remind you on time'), findsOneWidget);
      expect(store.settings.permissionsAsked, isTrue);
      expect(local.notificationRequests, 0);

      await tester.tap(find.byKey(const Key('permission-allow')));
      await tester.pumpAndSettle();

      expect(local.notificationRequests, 1);
      expect(local.exactRequests, 1);
      expect(find.byKey(const Key('notification-permission')), findsNothing);
      expect(find.byKey(const Key('exact-alarm-notice')), findsNothing);
    });

    testWidgets('only the exact alarm missing: only that is asked', (
      tester,
    ) async {
      final local = FakeLocalReminders()..exactAllowed = false;
      await _open(tester, local: local, store: _firstLaunch());

      await tester.tap(find.byKey(const Key('permission-allow')));
      await tester.pumpAndSettle();
      expect(local.notificationRequests, 0);
      expect(local.exactRequests, 1);
    });

    testWidgets('Not now: nothing is asked, the Home notice stays, and the '
        'question does not come back', (tester) async {
      final local = FakeLocalReminders()..notificationsAllowed = false;
      final store = _firstLaunch();
      await _open(tester, local: local, store: store);

      await tester.tap(find.byKey(const Key('permission-later')));
      await tester.pumpAndSettle();
      expect(local.notificationRequests, 0);
      expect(find.byKey(const Key('notification-permission')), findsOneWidget);

      // Next launch.
      await tester.pumpWidget(const SizedBox());
      await _open(tester, local: local, store: store);
      expect(find.byKey(const Key('permission-question')), findsNothing);
    });

    testWidgets('refused in Android\'s question: the notice stays on Home', (
      tester,
    ) async {
      final local = FakeLocalReminders()
        ..notificationsAllowed = false
        ..grantNotifications = false;
      await _open(tester, local: local, store: _firstLaunch());

      await tester.tap(find.byKey(const Key('permission-allow')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('notification-permission')), findsOneWidget);
    });

    testWidgets('everything already allowed: not asked', (tester) async {
      final store = _firstLaunch();
      await _open(tester, local: FakeLocalReminders(), store: store);

      expect(find.byKey(const Key('permission-question')), findsNothing);
      expect(store.settings.permissionsAsked, isFalse);
    });

    testWidgets('after the larger-text question, in Arabic', (tester) async {
      final local = FakeLocalReminders()..notificationsAllowed = false;
      await _open(
        tester,
        local: local,
        store: MemoryAssistantSettingsStore(
          const AssistantSettings(noorIntroduced: true),
        ),
        language: 'ar',
      );

      expect(find.byKey(const Key('larger-text-question')), findsOneWidget);
      expect(find.byKey(const Key('permission-question')), findsNothing);
      await tester.tap(find.byKey(const Key('larger-text-not-now')));
      await tester.pumpAndSettle();

      expect(find.text('عشان نفكّرك بمواعيدك'), findsOneWidget);
      expect(find.textContaining('إذن الإشعارات والمنبهات'), findsOneWidget);
      expect(find.text('يلا نسمح'), findsOneWidget);
    });

    for (final language in ['en', 'ar']) {
      testWidgets('2x text, $language: the question fits', (tester) async {
        final local = FakeLocalReminders()..notificationsAllowed = false;
        await _open(
          tester,
          local: local,
          store: _firstLaunch(),
          language: language,
          textScale: 2.0,
        );
        expect(find.byKey(const Key('permission-question')), findsOneWidget);
        expect(tester.takeException(), isNull);
      });
    }
  });

  group('Xiaomi, Redmi and POCO: the one-time battery tip', () {
    test('which makers count', () {
      for (final maker in ['Xiaomi', 'Redmi', 'POCO', ' xiaomi ']) {
        expect(isXiaomiFamily(maker), isTrue, reason: maker);
      }
      for (final maker in ['Google', 'samsung', 'OPPO', '']) {
        expect(isXiaomiFamily(maker), isFalse, reason: maker);
      }
    });

    testWidgets('shown on a Redmi; the buttons open the settings; Done '
        'closes it for good', (tester) async {
      final device = FakeDeviceSettings(maker: 'Redmi');
      final store = MemoryAssistantSettingsStore(
        const AssistantSettings(
          largerTextAsked: true,
          noorIntroduced: true,
          permissionsAsked: true,
        ),
      );
      await _open(
        tester,
        local: FakeLocalReminders(),
        store: store,
        device: device,
      );

      await scrollTo(tester, find.byKey(const Key('battery-tip')));
      expect(find.textContaining('No restrictions'), findsOneWidget);
      await tester.tap(find.byKey(const Key('battery-tip-autostart')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('battery-tip-battery')));
      await tester.pumpAndSettle();
      expect(device.opened, ['autostart', 'app']);

      await tester.tap(find.byKey(const Key('battery-tip-done')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('battery-tip')), findsNothing);
      expect(store.settings.batteryTipSeen, isTrue);
    });

    testWidgets('not shown on other phones', (tester) async {
      await _open(
        tester,
        local: FakeLocalReminders(),
        store: MemoryAssistantSettingsStore(
          const AssistantSettings(
            largerTextAsked: true,
            noorIntroduced: true,
            permissionsAsked: true,
          ),
        ),
      );
      expect(find.byKey(const Key('battery-tip')), findsNothing);
    });

    for (final language in ['en', 'ar']) {
      testWidgets('2x text, $language: the tip fits', (tester) async {
        await _open(
          tester,
          local: FakeLocalReminders(),
          store: MemoryAssistantSettingsStore(
            const AssistantSettings(
              largerTextAsked: true,
              noorIntroduced: true,
              permissionsAsked: true,
            ),
          ),
          device: FakeDeviceSettings(maker: 'Xiaomi'),
          language: language,
          textScale: 2.0,
        );
        await scrollTo(tester, find.byKey(const Key('battery-tip')));
        expect(tester.takeException(), isNull);
      });
    }
  });
}
