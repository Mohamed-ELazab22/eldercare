import 'package:eldercare/core/time/clock.dart';
import 'package:eldercare/features/medications/reminder_setup.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';
import '../../support/medications_fixtures.dart';
import '../../support/records_fixtures.dart' show items;

/// Friday 18 December 2026, 11:00 in Cairo (09:00 UTC).
final _now = DateTime.utc(2026, 12, 18, 9);

FakeBackend setupBackend({bool withDoses = true}) => FakeBackend()
  ..on('GET', '/profiles/me', (_) => FakeResponse(200, patientProfileJson()))
  ..on('GET', '/patients/u1/medications', (_) => FakeResponse(200, items([])))
  ..on('GET', '/personal-reminders', (_) => FakeResponse(200, items([])))
  ..on(
    'GET',
    '/me/occurrences',
    (_) => FakeResponse(
      200,
      occurrenceListJson([
        if (withDoses) occurrenceJson(at: DateTime.utc(2026, 12, 18, 18)),
      ]),
    ),
  );

Future<FakeLocalReminders> openHome(
  WidgetTester tester, {
  FakeBackend? backend,
  FakeLocalReminders? reminders,
  String phoneZone = 'Africa/Cairo',
  String language = 'en',
  double textScale = 1.0,
  FakeDeviceSettings? device,
}) async {
  final local = reminders ?? FakeLocalReminders();
  await pumpApp(
    tester,
    backend: backend ?? setupBackend(),
    storage: MemoryTokenStorage(session('a', 'r')),
    reminders: local,
    device: device,
    phoneZone: phoneZone,
    textScale: textScale,
    overrides: [clockProvider.overrideWithValue(() => _now)],
  );
  if (language != 'en') await setLanguage(tester, language);
  return local;
}

void main() {
  testWidgets('everything allowed and same zone: no notices', (tester) async {
    await openHome(tester);

    expect(find.byKey(const Key('timezone-notice')), findsNothing);
    expect(find.byKey(const Key('notification-permission')), findsNothing);
    expect(find.byKey(const Key('exact-alarm-notice')), findsNothing);
  });

  testWidgets('notifications off: explained; the button opens the app\'s '
      'notification settings; the notice goes once they are on', (
    tester,
  ) async {
    final local = FakeLocalReminders()..notificationsAllowed = false;
    final device = FakeDeviceSettings();
    await openHome(tester, reminders: local, device: device);

    expect(
      find.text(
        'ElderCare needs permission to show notifications so it can '
        'remind you at medication times.',
      ),
      findsOneWidget,
    );
    expect(local.notificationRequests, 0); // never asked without a tap

    await tester.tap(find.byKey(const Key('allow-notifications')));
    await tester.pumpAndSettle();
    expect(device.opened, ['notifications']);

    // Turned on in the settings; the app comes back to the foreground.
    local.notificationsAllowed = true;
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('notification-permission')), findsNothing);
  });

  testWidgets('no reminders yet: the permission notices still show', (
    tester,
  ) async {
    final local = FakeLocalReminders()
      ..notificationsAllowed = false
      ..exactAllowed = false;
    await openHome(
      tester,
      backend: setupBackend(withDoses: false),
      reminders: local,
    );

    expect(find.byKey(const Key('notification-permission')), findsOneWidget);
    expect(find.byKey(const Key('exact-alarm-notice')), findsOneWidget);
  });

  testWidgets('exact alarms refused: notice, explanation, then settings', (
    tester,
  ) async {
    final local = FakeLocalReminders()..exactAllowed = false;
    await openHome(tester, reminders: local);

    expect(
      find.text(
        'Reminders may come a few minutes late, '
        'because exact alarms are not allowed.',
      ),
      findsOneWidget,
    );
    expect(local.exactFlags.values, everyElement(isFalse));

    await tester.tap(find.byKey(const Key('open-exact-alarm')));
    await tester.pumpAndSettle();
    expect(find.textContaining('"Alarms & reminders"'), findsOneWidget);
    expect(local.exactRequests, 0);

    await tester.tap(find.byKey(const Key('open-exact-alarm-settings')));
    await tester.pumpAndSettle();
    expect(local.exactRequests, 1);
    expect(find.byKey(const Key('open-exact-alarm-settings')), findsNothing);

    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('exact-alarm-notice')), findsNothing);
    expect(local.exactFlags.values, everyElement(isTrue));
  });

  testWidgets('exact alarms refused again: the notice stays', (tester) async {
    final local = FakeLocalReminders()
      ..exactAllowed = false
      ..grantExact = false;
    await openHome(tester, reminders: local);

    await tester.tap(find.byKey(const Key('open-exact-alarm')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('open-exact-alarm-settings')));
    await tester.pumpAndSettle();
    await tester.pageBack();
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('exact-alarm-notice')), findsOneWidget);
  });

  testWidgets('phone in another zone: notice names both zones', (tester) async {
    await openHome(tester, phoneZone: 'Europe/London');

    expect(
      find.text(
        "Your phone's time zone (Europe/London) is different from your "
        'profile (Africa/Cairo). Medication times follow your profile.',
      ),
      findsOneWidget,
    );
  });

  testWidgets('a zone name the app does not know shows no notice', (
    tester,
  ) async {
    await openHome(tester, phoneZone: 'Egypt');

    expect(find.byKey(const Key('timezone-notice')), findsNothing);
  });

  test('sameTimeNow compares the current offsets', () {
    expect(sameTimeNow('Africa/Cairo', 'Africa/Cairo', _now), isTrue);
    // An unknown name (an alias here) cannot be compared: no warning.
    expect(sameTimeNow('Africa/Cairo', 'Egypt', _now), isTrue);
    expect(sameTimeNow('Africa/Cairo', 'Europe/London', _now), isFalse);
    // Cairo and Johannesburg are both UTC+2 in December.
    expect(sameTimeNow('Africa/Cairo', 'Africa/Johannesburg', _now), isTrue);
  });

  testWidgets('help screen from My medications: battery-saver steps', (
    tester,
  ) async {
    await openHome(tester);
    await scrollTo(tester, find.byKey(const Key('open-my-medications')));
    await tester.tap(find.byKey(const Key('open-my-medications')));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('reminder-help')));
    await tester.pumpAndSettle();

    expect(find.text('Help with reminders'), findsOneWidget);
    expect(find.textContaining('Xiaomi and Redmi'), findsOneWidget);
    expect(find.textContaining('Autostart'), findsOneWidget);
    expect(find.textContaining('"No restrictions"'), findsOneWidget);
    expect(find.textContaining('once every 3 days'), findsOneWidget);
  });

  for (final language in ['en', 'ar']) {
    testWidgets('all notices at 1.5x text have no overflow, $language', (
      tester,
    ) async {
      await openHome(
        tester,
        reminders: FakeLocalReminders()
          ..notificationsAllowed = false
          ..exactAllowed = false,
        phoneZone: 'Europe/London',
        language: language,
        textScale: 1.5,
      );
      await scrollTo(tester, find.byKey(const Key('exact-alarm-notice')));

      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('Arabic notice is right to left', (tester) async {
    await openHome(tester, phoneZone: 'Europe/London', language: 'ar');

    expect(
      directionOf(tester, find.byKey(const Key('timezone-notice'))),
      TextDirection.rtl,
    );
  });

  testWidgets('tap targets with all notices are large enough', (tester) async {
    await openHome(
      tester,
      reminders: FakeLocalReminders()
        ..notificationsAllowed = false
        ..exactAllowed = false,
    );

    await expectAccessibleTapTargets(tester);
  });
}
