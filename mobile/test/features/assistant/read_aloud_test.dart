import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';
import '../../support/medications_fixtures.dart';

Map<String, dynamic> instruction({
  String status = 'approved',
  Map<String, dynamic> content = const {},
}) {
  final current = {
    'version_number': 1,
    'content': {
      'goals': 'Walk without pain',
      'patient_instructions': 'Walk 20 minutes every morning',
      'rehab_instructions': null,
      'precautions': 'توقف لو حسيت بدوخة',
      ...content,
    },
    'is_approved': status == 'approved',
    'approved_at': '2026-12-20T10:00:00Z',
    'created_at': '2026-12-20T10:00:00Z',
  };
  return {
    'id': 'i1',
    'patient_id': 'u1',
    'doctor': {'user_id': 'd1', 'full_name': 'Dr. Mona Adel'},
    'recipient_role': 'patient',
    'referral_id': null,
    'origin': 'plain_text',
    'status': status,
    'current': current,
    'history': null,
    'created_at': '2026-12-20T10:00:00Z',
    'updated_at': '2026-12-20T10:00:00Z',
  };
}

Future<void> openInstructions(
  WidgetTester tester,
  FakeSpeech speech, {
  Map<String, dynamic>? item,
  String language = 'en',
}) async {
  final backend = FakeBackend()
    ..on(
      'GET',
      '/profiles/me',
      (_) => FakeResponse(200, {
        ...patientProfileJson(),
        'preferred_language': language,
      }),
    )
    ..on(
      'GET',
      '/patients/u1/instructions',
      (_) => FakeResponse(200, {
        'items': [item ?? instruction()],
      }),
    );
  await pumpApp(
    tester,
    backend: backend,
    storage: MemoryTokenStorage(session('a', 'r')),
    languageStore: MemoryLanguageStore(language),
    speech: speech,
  );
  await pushRoute(tester, '/patient/instructions');
}

Finder get readButton => find.byKey(const Key('read-aloud-i1'));

void main() {
  testWidgets('reads each part with the voice of its own language', (
    tester,
  ) async {
    final speech = FakeSpeech();
    await openInstructions(tester, speech);

    await tester.tap(readButton);
    await tester.pumpAndSettle();

    expect(speech.spoken, [
      (text: 'Instructions for the patient', language: 'en'),
      (text: 'Walk 20 minutes every morning', language: 'en'),
      (text: 'Goals', language: 'en'),
      (text: 'Walk without pain', language: 'en'),
      (text: 'Precautions', language: 'en'),
      (text: 'توقف لو حسيت بدوخة', language: 'ar'),
    ]);
    // Done: the button is back.
    expect(readButton, findsOneWidget);
  });

  testWidgets('no Arabic voice: the button is disabled with the reason, and '
      'the text stays', (tester) async {
    final speech = FakeSpeech()..voices.remove('ar');
    await openInstructions(tester, speech);

    final button = tester.widget<ButtonStyleButton>(readButton);
    expect(button.onPressed, isNull);
    expect(
      find.text('No Arabic voice on this phone. Please read the text above.'),
      findsOneWidget,
    );
    expect(find.textContaining('توقف لو حسيت بدوخة'), findsOneWidget);
    expect(speech.spoken, isEmpty);
  });

  testWidgets('English text only: a missing Arabic voice does not matter', (
    tester,
  ) async {
    final speech = FakeSpeech()..voices.remove('ar');
    await openInstructions(
      tester,
      speech,
      item: instruction(content: {'precautions': 'Stop if dizzy'}),
    );

    await tester.tap(readButton);
    await tester.pumpAndSettle();
    expect(speech.spoken.map((s) => s.language), everyElement('en'));
  });

  testWidgets('the engine fails: reading stops with a visible message', (
    tester,
  ) async {
    final speech = FakeSpeech()..fail = true;
    await openInstructions(tester, speech);

    await tester.tap(readButton);
    await tester.pumpAndSettle();

    expect(speech.spoken, hasLength(1));
    expect(
      find.text(
        "Reading stopped because the phone's voice did not work. "
        'Please read the text above.',
      ),
      findsOneWidget,
    );
  });

  testWidgets('Stop ends the reading', (tester) async {
    final speech = FakeSpeech()..hold = Completer<void>();
    await openInstructions(tester, speech);

    await tester.tap(readButton);
    await tester.pump();
    expect(find.byKey(const Key('read-aloud-stop-i1')), findsOneWidget);

    await tester.tap(find.byKey(const Key('read-aloud-stop-i1')));
    await tester.pumpAndSettle();

    expect(speech.stops, greaterThanOrEqualTo(1));
    expect(speech.spoken, hasLength(1)); // nothing after the stop
    expect(readButton, findsOneWidget);
  });

  testWidgets('leaving the screen stops the reading', (tester) async {
    final speech = FakeSpeech()..hold = Completer<void>();
    await openInstructions(tester, speech);
    await tester.tap(readButton);
    await tester.pump();

    await tester.pageBack();
    await tester.pumpAndSettle();

    expect(speech.stops, greaterThanOrEqualTo(1));
    expect(speech.spoken, hasLength(1));
  });

  testWidgets('Arabic app: headings with the Arabic voice', (tester) async {
    final speech = FakeSpeech();
    await openInstructions(tester, speech, language: 'ar');

    await tester.tap(readButton);
    await tester.pumpAndSettle();

    expect(speech.spoken.first, (text: 'تعليمات للمريض', language: 'ar'));
    expect(speech.spoken[1].language, 'en'); // the doctor wrote in English
  });

  group('"Test the voice" in the settings', () {
    Future<void> openSettings(WidgetTester tester, FakeSpeech speech) async {
      final backend = FakeBackend()
        ..on(
          'GET',
          '/profiles/me',
          (_) => FakeResponse(200, patientProfileJson()),
        );
      await pumpApp(
        tester,
        backend: backend,
        storage: MemoryTokenStorage(session('a', 'r')),
        speech: speech,
      );
      await pushRoute(tester, '/profile/assistant');
      await scrollTo(tester, find.byKey(const Key('test-voice')));
      await tester.tap(find.byKey(const Key('test-voice')));
      await tester.pumpAndSettle();
    }

    testWidgets('says a sample and shows the Arabic voice is installed', (
      tester,
    ) async {
      final speech = FakeSpeech();
      await openSettings(tester, speech);

      expect(speech.spoken, [
        (text: 'Hello. I am the ElderCare assistant.', language: 'en'),
      ]);
      expect(find.text('Arabic voice: installed.'), findsOneWidget);
    });

    testWidgets('no Arabic voice: says so and how to add one', (tester) async {
      final speech = FakeSpeech()..voices.remove('ar');
      await openSettings(tester, speech);

      expect(
        find.textContaining('Arabic voice: not installed'),
        findsOneWidget,
      );
      expect(find.textContaining('Text-to-speech'), findsOneWidget);
    });
  });
}
