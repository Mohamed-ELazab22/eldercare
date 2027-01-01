import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/features/assistant/assistant_settings.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';

FakeBackend settingsBackend(UserRole role) {
  final backend = FakeBackend();
  backend.on(
    'GET',
    '/profiles/me',
    (_) => FakeResponse(
      200,
      role == UserRole.patient
          ? {
              'user_id': 'u1',
              'email': 'patient@example.test',
              'role': 'patient',
              'full_name': 'Sara Ali',
              'date_of_birth': '1950-03-01',
              'gender': 'female',
              'timezone': 'Africa/Cairo',
              'preferred_language': 'en',
              'emergency_contact': null,
            }
          : {
              'user_id': 'u1',
              'email': '${role.apiName}@example.test',
              'role': role.apiName,
              'full_name': 'Ahmed Kamal',
              'specialty': 'geriatrics',
              'demo_institution': 'Demo Clinic',
              'is_demo_account': true,
              'profile_completed': true,
            },
    ),
  );
  return backend;
}

Future<void> openSettings(
  WidgetTester tester, {
  UserRole role = UserRole.patient,
  MemoryAssistantSettingsStore? store,
  double textScale = 1.0,
}) async {
  await pumpApp(
    tester,
    backend: settingsBackend(role),
    storage: MemoryTokenStorage(session('a', 'r', role: role)),
    assistantStore:
        store ??
        MemoryAssistantSettingsStore(
          const AssistantSettings(largerTextAsked: true),
        ),
    textScale: textScale,
  );
  await pushRoute(tester, '/profile');
  final button = find.byKey(const Key('open-assistant-settings'));
  await scrollTo(tester, button);
  await tester.tap(button);
  await tester.pumpAndSettle();
}

bool switchValue(WidgetTester tester, String key) =>
    tester.widget<SwitchListTile>(find.byKey(Key(key))).value;

void main() {
  group('settings values', () {
    test('defaults: elderly mode off, names off, voice by role', () {
      const s = AssistantSettings();
      expect(s.elderlyMode, isFalse);
      expect(s.sayNames, isFalse);
      expect(s.largerTextAsked, isFalse);
      expect(s.voiceFor(UserRole.patient), isTrue);
      expect(s.voiceFor(UserRole.doctor), isFalse);
      expect(s.voiceFor(UserRole.physiotherapist), isFalse);
    });

    test('a chosen voice setting wins over the role default', () {
      expect(
        const AssistantSettings(voiceOn: false).voiceFor(UserRole.patient),
        isFalse,
      );
      expect(
        const AssistantSettings(voiceOn: true).voiceFor(UserRole.doctor),
        isTrue,
      );
    });

    test('saved and read back unchanged', () {
      const s = AssistantSettings(
        elderlyMode: true,
        voiceOn: false,
        sayNames: true,
        largerTextAsked: true,
      );
      expect(AssistantSettings.fromJson(s.toJson()), s);
      expect(
        AssistantSettings.fromJson(const AssistantSettings().toJson()),
        const AssistantSettings(),
      );
    });

    test('damaged values fall back to the defaults', () {
      expect(
        AssistantSettings.fromJson({
          'elderly_mode': 'yes',
          'voice_on': 1,
          'say_names': null,
        }),
        const AssistantSettings(),
      );
    });
  });

  testWidgets('patient: reached from Profile, voice on, the rest off', (
    tester,
  ) async {
    await openSettings(tester);

    expect(find.text('Noor and display'), findsWidgets);
    expect(switchValue(tester, 'elderly-mode'), isFalse);
    expect(switchValue(tester, 'assistant-voice'), isTrue);
    expect(switchValue(tester, 'say-names'), isFalse);
    // M13: the daily games card is on by default for patients (ADR-039).
    await scrollTo(tester, find.byKey(const Key('mind-games')));
    expect(switchValue(tester, 'mind-games'), isTrue);
    await scrollTo(
      tester,
      find.text('These settings are kept on this phone only.'),
    );
    expect(
      find.text('These settings are kept on this phone only.'),
      findsOneWidget,
    );
  });

  for (final role in [UserRole.doctor, UserRole.physiotherapist]) {
    testWidgets('${role.apiName}: the voice is off by default', (tester) async {
      await openSettings(tester, role: role);

      expect(switchValue(tester, 'assistant-voice'), isFalse);
      expect(switchValue(tester, 'elderly-mode'), isFalse);
      // The daily games are for patients only.
      expect(find.byKey(const Key('mind-games')), findsNothing);
    });
  }

  testWidgets('each change is shown at once and saved on the phone', (
    tester,
  ) async {
    final store = MemoryAssistantSettingsStore(
      const AssistantSettings(largerTextAsked: true, noorIntroduced: true),
    );
    await openSettings(tester, store: store);

    await tester.tap(find.byKey(const Key('say-names')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('assistant-voice')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('elderly-mode')));
    await tester.pumpAndSettle();

    expect(switchValue(tester, 'say-names'), isTrue);
    expect(switchValue(tester, 'assistant-voice'), isFalse);
    expect(switchValue(tester, 'elderly-mode'), isTrue);
    expect(
      store.settings,
      const AssistantSettings(
        elderlyMode: true,
        voiceOn: false,
        sayNames: true,
        largerTextAsked: true,
        noorIntroduced: true,
      ),
    );
    expect(store.saves, 3);
  });

  testWidgets('saved settings are applied when the app starts', (tester) async {
    await openSettings(
      tester,
      store: MemoryAssistantSettingsStore(
        const AssistantSettings(
          sayNames: true,
          voiceOn: false,
          largerTextAsked: true,
        ),
      ),
    );

    expect(switchValue(tester, 'say-names'), isTrue);
    expect(switchValue(tester, 'assistant-voice'), isFalse);
  });

  testWidgets('Arabic: right to left, Arabic titles', (tester) async {
    await openSettings(tester);
    await setLanguage(tester, 'ar');

    expect(find.text('نور وطريقة العرض'), findsWidgets);
    expect(find.text('خط أكبر وأوضح'), findsOneWidget);
    expect(
      directionOf(tester, find.byKey(const Key('elderly-mode'))),
      TextDirection.rtl,
    );
  });

  for (final scale in [1.5, 2.0]) {
    for (final language in ['en', 'ar']) {
      testWidgets('large text (${scale}x) has no overflow, $language', (
        tester,
      ) async {
        await openSettings(tester, textScale: scale);
        if (language == 'ar') await setLanguage(tester, 'ar');

        expect(tester.takeException(), isNull);
        await expectAccessibleTapTargets(tester);
      });
    }
  }
}
