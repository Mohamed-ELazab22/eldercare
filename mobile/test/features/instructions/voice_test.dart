import 'package:dio/dio.dart';
import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/features/instructions/voice_recorder.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/care_fixtures.dart';
import '../../support/fake_backend.dart';
import '../../support/records_fixtures.dart' show items;

/// Voice instructions on the doctor's side (FR-058–FR-064). The microphone is
/// a fake recorder; the server is the scripted FakeBackend.
class FakeRecorder implements VoiceRecorder {
  FakeRecorder({this.permission = true, this.failStart = false});
  final bool permission;
  final bool failStart;
  int starts = 0;
  bool cancelled = false;
  bool disposed = false;

  @override
  Future<bool> hasPermission() async => permission;

  @override
  Future<void> start() async {
    if (disposed) throw StateError('disposed');
    if (failStart) throw StateError('microphone busy');
    starts++;
  }

  @override
  Future<List<int>?> stop() async => [0, 0, 0, 24, 102, 116, 121, 112, 1, 2];

  @override
  Future<void> cancel() async => cancelled = true;

  @override
  Future<void> dispose() async => disposed = true;
}

const _content = {
  'goals': null,
  'patient_instructions': 'Concor 2.5 mg once daily after breakfast',
  'rehab_instructions': null,
  'precautions': null,
};

Map<String, dynamic> voiceJson(
  String status, {
  String? stage,
  String? code,
  bool edited = false,
  String transcript = 'كونكور اتنين ونص مللي مرة في اليوم',
  List<String> missing = const [],
}) => {
  'instruction_id': 'v1',
  'status': status,
  'error_stage': stage,
  'error_code': code,
  'duration_seconds': 3,
  'transcript': status == 'draft_ready' || stage == 'structuring'
      ? transcript
      : null,
  'raw_transcript': null,
  'transcript_edited': edited,
  'missing_terms': missing,
  'asr_model': 'x',
  'audio_available': true,
  'created_at': '2026-12-23T10:00:00Z',
  'updated_at': '2026-12-23T10:00:00Z',
};

Map<String, dynamic> voiceInstructionJson({String status = 'draft'}) {
  final version = {
    'version_number': 1,
    'content': _content,
    'is_approved': status == 'approved',
    'approved_at': null,
    'created_at': '2026-12-23T10:00:00Z',
  };
  return {
    'id': 'v1',
    'patient_id': 'p1',
    'doctor': {'user_id': 'u1', 'full_name': 'Dr. Mona Adel'},
    'recipient_role': 'patient',
    'referral_id': null,
    'origin': 'voice_ai',
    'status': status,
    'current': status == 'approved' ? version : null,
    'draft': status == 'draft' ? version : null,
    'history': [version],
    'created_at': '2026-12-23T10:00:00Z',
    'updated_at': '2026-12-23T10:00:00Z',
  };
}

/// A doctor with an active relationship to patient p1, and a server that
/// answers a voice upload and then the given processing states in turn.
FakeBackend _backend({
  List<Map<String, dynamic>> states = const [],
  List<Map<String, dynamic>> listed = const [],
}) {
  var polls = 0;
  return FakeBackend()
    ..on('GET', '/profiles/me', (_) => FakeResponse.error(404, 'x'))
    ..on('GET', '/invitations', (_) => const FakeResponse(200, {'items': []}))
    ..on(
      'GET',
      '/relationships',
      (_) => FakeResponse(200, {
        'items': [
          relationshipJson(
            scopes: ['medical_records'],
            counterpart: patientCounterpartJson(),
          ),
        ],
      }),
    )
    ..on(
      'GET',
      '/patients/p1/instructions',
      (_) => FakeResponse(200, items(listed)),
    )
    ..on(
      'POST',
      '/patients/p1/instructions/voice',
      (_) => FakeResponse(202, {
        'instruction': voiceInstructionJson(),
        'voice': voiceJson('uploaded'),
      }),
    )
    ..on('GET', '/instructions/v1/voice', (_) {
      final state = states[polls < states.length ? polls : states.length - 1];
      polls++;
      return FakeResponse(200, state);
    })
    ..on(
      'GET',
      '/instructions/v1',
      (_) => FakeResponse(200, voiceInstructionJson()),
    )
    ..on(
      'POST',
      '/instructions/v1/approve',
      (_) => FakeResponse(200, voiceInstructionJson(status: 'approved')),
    )
    ..on(
      'POST',
      '/instructions/v1/reject',
      (_) => FakeResponse(200, voiceInstructionJson(status: 'rejected')),
    );
}

Future<void> _openForm(
  WidgetTester tester,
  FakeBackend backend,
  FakeRecorder recorder, {
  MemoryLanguageStore? language,
  double textScale = 1.0,
}) async {
  await pumpApp(
    tester,
    backend: backend,
    storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
    languageStore: language,
    textScale: textScale,
    overrides: [voiceRecorderFactoryProvider.overrideWithValue(() => recorder)],
  );
  await pushRoute(tester, '/doctor/patients/p1');
  await scrollTo(tester, find.byKey(const Key('section-instructions')));
  await tester.tap(find.byKey(const Key('section-instructions')));
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(const Key('new-instruction')));
  await tester.pumpAndSettle();
}

/// Lets requests and page transitions finish without reaching the next
/// 2-second poll (pumpAndSettle would run on while a spinner turns).
Future<void> _settle(WidgetTester tester) async {
  for (var i = 0; i < 12; i++) {
    await tester.pump(const Duration(milliseconds: 50));
  }
}

/// The next poll.
Future<void> _poll(WidgetTester tester) async {
  await tester.pump(const Duration(seconds: 2));
  await _settle(tester);
}

Future<void> _recordAndSend(WidgetTester tester) async {
  await scrollTo(tester, find.byKey(const Key('record-instruction')));
  await tester.tap(find.byKey(const Key('record-instruction')));
  await tester.pumpAndSettle();
  expect(find.textContaining("Do not say the patient's name"), findsOneWidget);
  await tester.tap(find.byKey(const Key('voice-start')));
  await tester.pump();
  await tester.pump(const Duration(seconds: 3));
  expect(find.text('Recording… 0:03'), findsOneWidget);
  await tester.tap(find.byKey(const Key('voice-stop')));
  await tester.pumpAndSettle();
  expect(find.text('Recorded 0:03'), findsOneWidget);
  await tester.tap(find.byKey(const Key('voice-send')));
  await _settle(tester);
}

/// Opens patient p1's voice draft from the instruction list.
Future<void> _openDraft(
  WidgetTester tester,
  FakeBackend backend, {
  MemoryLanguageStore? language,
  double textScale = 1.0,
}) async {
  await pumpApp(
    tester,
    backend: backend,
    storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
    languageStore: language,
    textScale: textScale,
    overrides: [
      voiceRecorderFactoryProvider.overrideWithValue(FakeRecorder.new),
    ],
  );
  await pushRoute(tester, '/doctor/patients/p1');
  await scrollTo(tester, find.byKey(const Key('section-instructions')));
  await tester.tap(find.byKey(const Key('section-instructions')));
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(const Key('open-draft-v1')));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('a doctor records, follows the processing, edits the AI draft '
      'and approves it', (tester) async {
    final backend = _backend(
      states: [
        voiceJson('transcribing'),
        voiceJson('structuring'),
        voiceJson('draft_ready'),
      ],
    );
    await _openForm(tester, backend, FakeRecorder());
    await _recordAndSend(tester);

    final upload = backend.calls('/patients/p1/instructions/voice').single;
    final form = upload.data as FormData;
    expect(Map.fromEntries(form.fields), {
      'recipient': 'patient',
      'duration_seconds': '3',
    });
    expect(form.files.single.value.filename, 'instruction.m4a');

    // FR-060: the status is shown while the server works.
    expect(find.text('Turning speech into text…'), findsOneWidget);
    await _poll(tester);
    expect(find.text('Preparing the draft…'), findsOneWidget);
    await _poll(tester);

    // FR-063: clearly marked as an AI draft, not delivered.
    expect(find.byKey(const Key('ai-draft-banner')), findsOneWidget);
    expect(find.textContaining('AI DRAFT — not delivered'), findsOneWidget);
    expect(find.textContaining('كونكور'), findsOneWidget);
    expect(find.text(_content['patient_instructions']!), findsOneWidget);
    expect(find.byKey(const Key('voice-missing-terms')), findsNothing);

    await scrollTo(tester, find.byKey(const Key('draft-patient')));
    await tester.enterText(
      find.byKey(const Key('draft-patient')),
      'Concor 2.5 mg once daily',
    );
    await scrollTo(tester, find.byKey(const Key('draft-precautions')));
    await tester.enterText(
      find.byKey(const Key('draft-precautions')),
      'Stop if dizzy',
    );
    await scrollTo(tester, find.byKey(const Key('voice-approve')));
    await tester.tap(find.byKey(const Key('voice-approve')));
    await tester.pumpAndSettle();

    final sent =
        (backend.calls('/instructions/v1/approve').single.data
                as Map)['content']
            as Map;
    expect(sent['patient_instructions'], 'Concor 2.5 mg once daily');
    expect(sent['precautions'], 'Stop if dizzy');
    // Back on the instruction list.
    expect(find.byKey(const Key('new-instruction')), findsOneWidget);
  });

  testWidgets('a refused microphone shows how to go on, and nothing is '
      'uploaded', (tester) async {
    final backend = _backend(states: [voiceJson('draft_ready')]);
    await _openForm(tester, backend, FakeRecorder(permission: false));
    await scrollTo(tester, find.byKey(const Key('record-instruction')));
    await tester.tap(find.byKey(const Key('record-instruction')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('voice-start')));
    await tester.pumpAndSettle();
    expect(
      find.textContaining('Microphone access was refused'),
      findsOneWidget,
    );
    expect(backend.calls('/patients/p1/instructions/voice'), isEmpty);
  });

  testWidgets('the screen keeps its recorder while open and disposes it when '
      'closed; a microphone error is shown', (tester) async {
    final recorder = FakeRecorder(failStart: true);
    final backend = _backend(states: [voiceJson('draft_ready')]);
    await _openForm(tester, backend, recorder);
    await scrollTo(tester, find.byKey(const Key('record-instruction')));
    await tester.tap(find.byKey(const Key('record-instruction')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('voice-start')));
    await tester.pumpAndSettle();
    expect(recorder.disposed, isFalse);
    expect(find.text('Something went wrong. Try again.'), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(recorder.disposed, isTrue);
  });

  testWidgets('opening the record screen and going back without recording '
      'never makes a recorder, and closes without an error', (tester) async {
    var made = 0;
    await pumpApp(
      tester,
      backend: _backend(),
      storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
      overrides: [
        voiceRecorderFactoryProvider.overrideWithValue(() {
          made++;
          return FakeRecorder();
        }),
      ],
    );
    await pushRoute(tester, '/doctor/patients/p1');
    await scrollTo(tester, find.byKey(const Key('section-instructions')));
    await tester.tap(find.byKey(const Key('section-instructions')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('new-instruction')));
    await tester.pumpAndSettle();
    await scrollTo(tester, find.byKey(const Key('record-instruction')));
    await tester.tap(find.byKey(const Key('record-instruction')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('voice-start')), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    expect(made, 0);
  });

  testWidgets('after a failure the doctor can retry, or reject and write '
      'plain text instead', (tester) async {
    final backend =
        _backend(
          states: [
            voiceJson('failed', stage: 'transcription', code: 'asr_failed'),
          ],
        )..on(
          'POST',
          '/instructions/v1/voice/retry',
          (_) => FakeResponse(202, voiceJson('transcribing')),
        );
    await _openForm(tester, backend, FakeRecorder());
    await _recordAndSend(tester);
    expect(
      find.text('The recording could not be turned into text.'),
      findsOneWidget,
    );

    await tester.tap(find.byKey(const Key('voice-retry')));
    await _settle(tester);
    expect(backend.calls('/instructions/v1/voice/retry'), hasLength(1));
    expect(find.text('Turning speech into text…'), findsOneWidget);
    await _poll(tester); // the server reports the failure again

    await scrollTo(tester, find.byKey(const Key('voice-write-plain')));
    await tester.tap(find.byKey(const Key('voice-write-plain')));
    await tester.pumpAndSettle();
    expect(backend.calls('/instructions/v1/reject'), hasLength(1));
    // Back on the plain-text form.
    expect(find.byKey(const Key('save-instruction')), findsOneWidget);
    expect(find.byKey(const Key('instruction-patient')), findsOneWidget);
  });

  testWidgets('a corrected transcript is sent to make the draft again', (
    tester,
  ) async {
    final backend =
        _backend(
          states: [
            voiceJson('draft_ready'),
            voiceJson('draft_ready', edited: true, transcript: 'Concor 5 mg'),
          ],
        )..on(
          'POST',
          '/instructions/v1/voice/restructure',
          (_) => FakeResponse(202, voiceJson('structuring')),
        );
    await _openForm(tester, backend, FakeRecorder());
    await _recordAndSend(tester);
    await tester.enterText(
      find.byKey(const Key('voice-transcript')),
      'Concor 5 mg once daily',
    );
    await tester.tap(find.byKey(const Key('voice-remake')));
    await _settle(tester);
    expect(backend.calls('/instructions/v1/voice/restructure').single.data, {
      'transcript': 'Concor 5 mg once daily',
    });
    expect(find.text('Preparing the draft…'), findsOneWidget);
    await _poll(tester);
    expect(find.text('Corrected by you'), findsOneWidget);
  });

  testWidgets('a voice draft in the list opens the draft screen; rejecting '
      'asks first', (tester) async {
    final backend = _backend(
      states: [voiceJson('draft_ready')],
      listed: [voiceInstructionJson()],
    );
    await pumpApp(
      tester,
      backend: backend,
      storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
      overrides: [
        voiceRecorderFactoryProvider.overrideWithValue(FakeRecorder.new),
      ],
    );
    await pushRoute(tester, '/doctor/patients/p1');
    await scrollTo(tester, find.byKey(const Key('section-instructions')));
    await tester.tap(find.byKey(const Key('section-instructions')));
    await tester.pumpAndSettle();
    expect(find.text('Draft, not delivered'), findsOneWidget);
    await tester.tap(find.byKey(const Key('open-draft-v1')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('ai-draft-banner')), findsOneWidget);

    await scrollTo(tester, find.byKey(const Key('voice-reject')));
    await tester.tap(find.byKey(const Key('voice-reject')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('confirm-no')));
    await tester.pumpAndSettle();
    expect(backend.calls('/instructions/v1/reject'), isEmpty);
    await tester.tap(find.byKey(const Key('voice-reject')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('confirm-reject-draft')));
    await tester.pumpAndSettle();
    expect(backend.calls('/instructions/v1/reject'), hasLength(1));
    expect(find.byKey(const Key('new-instruction')), findsOneWidget);
  });

  testWidgets('Arabic: the draft screen is right to left', (tester) async {
    final backend = _backend(states: [voiceJson('draft_ready')]);
    await _openForm(
      tester,
      backend,
      FakeRecorder(),
      language: MemoryLanguageStore('ar'),
    );
    await _recordAndSendArabic(tester);
    expect(
      directionOf(tester, find.byKey(const Key('ai-draft-banner'))),
      TextDirection.rtl,
    );
    expect(find.textContaining('مسودة من الذكاء الاصطناعي'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('the Arabic draft screen at 1.5x text has no overflow', (
    tester,
  ) async {
    final backend = _backend(states: [voiceJson('draft_ready')]);
    await _openForm(
      tester,
      backend,
      FakeRecorder(),
      language: MemoryLanguageStore('ar'),
      textScale: 1.5,
    );
    await _recordAndSendArabic(tester);
    expect(find.byKey(const Key('ai-draft-banner')), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  // Phone test review: "الصبح" was said but dropped from the draft silently.
  testWidgets('words missing from the draft are a warning; Approve still '
      'works', (tester) async {
    final backend = _backend(
      states: [
        voiceJson('draft_ready', missing: ['الصبح', 'خمسة']),
      ],
      listed: [voiceInstructionJson()],
    );
    await _openDraft(tester, backend);
    final warning = find.byKey(const Key('voice-missing-terms'));
    expect(warning, findsOneWidget);
    expect(
      find.descendant(
        of: warning,
        matching: find.text('Check doses and times'),
      ),
      findsOneWidget,
    );
    expect(
      find.descendant(
        of: warning,
        matching: find.textContaining('«الصبح», «خمسة»'),
      ),
      findsOneWidget,
    );
    // The draft is not changed and approving is not blocked (ADR-004).
    expect(find.text(_content['patient_instructions']!), findsOneWidget);
    await scrollTo(tester, find.byKey(const Key('voice-approve')));
    await tester.tap(find.byKey(const Key('voice-approve')));
    await tester.pumpAndSettle();
    expect(backend.calls('/instructions/v1/approve'), hasLength(1));
  });

  testWidgets('saving the draft checks the words again', (tester) async {
    final backend =
        _backend(
          states: [
            voiceJson('draft_ready', missing: ['الصبح']),
            voiceJson('draft_ready'),
          ],
          listed: [voiceInstructionJson()],
        )..on(
          'PUT',
          '/instructions/v1/draft',
          (_) => FakeResponse(200, voiceInstructionJson()),
        );
    await _openDraft(tester, backend);
    expect(find.byKey(const Key('voice-missing-terms')), findsOneWidget);
    await tester.enterText(
      find.byKey(const Key('draft-patient')),
      'كونكور ٥ مللي الصبح',
    );
    await scrollTo(tester, find.byKey(const Key('voice-save-draft')));
    await tester.tap(find.byKey(const Key('voice-save-draft')));
    await tester.pumpAndSettle();
    expect(backend.calls('/instructions/v1/draft'), hasLength(1));
    expect(find.byKey(const Key('voice-missing-terms')), findsNothing);
  });

  testWidgets('Arabic warning at 1.5x text has no overflow', (tester) async {
    final backend = _backend(
      states: [
        voiceJson('draft_ready', missing: ['الصبح', 'قبل الأكل']),
      ],
      listed: [voiceInstructionJson()],
    );
    await _openDraft(
      tester,
      backend,
      language: MemoryLanguageStore('ar'),
      textScale: 1.5,
    );
    expect(find.text('راجع الجرعات والمواعيد'), findsOneWidget);
    expect(find.textContaining('«الصبح»، «قبل الأكل»'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}

Future<void> _recordAndSendArabic(WidgetTester tester) async {
  await scrollTo(tester, find.byKey(const Key('record-instruction')));
  await tester.tap(find.byKey(const Key('record-instruction')));
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(const Key('voice-start')));
  await tester.pump(const Duration(seconds: 1));
  await tester.tap(find.byKey(const Key('voice-stop')));
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(const Key('voice-send')));
  await _settle(tester);
}
