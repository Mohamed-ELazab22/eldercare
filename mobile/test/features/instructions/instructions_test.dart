import 'package:eldercare/core/auth/session.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/care_fixtures.dart';
import '../../support/fake_backend.dart';
import '../../support/records_fixtures.dart' show items;

/// The signed-in user is always u1.
Map<String, dynamic> instructionJson({
  String id = 'i1',
  String recipient = 'patient',
  String? referralId,
  String patientId = 'u1',
  Map<String, dynamic>? content,
  int version = 1,
  bool withHistory = false,
}) {
  final current = {
    'version_number': version,
    'content': {
      'goals': null,
      'patient_instructions': 'Walk 20 minutes every morning',
      'rehab_instructions': null,
      'precautions': 'Stop if you feel dizzy',
      ...?content,
    },
    'is_approved': true,
    'approved_at': '2026-12-20T10:00:00Z',
    'created_at': '2026-12-20T10:00:00Z',
  };
  return {
    'id': id,
    'patient_id': patientId,
    'doctor': {'user_id': 'd1', 'full_name': 'Dr. Mona Adel'},
    'recipient_role': recipient,
    'referral_id': referralId,
    'origin': 'plain_text',
    'status': 'approved',
    'current': current,
    'history': withHistory ? [current] : null,
    'created_at': '2026-12-20T10:00:00Z',
    'updated_at': '2026-12-20T10:00:00Z',
  };
}

Map<String, dynamic> _referral({String doctorId = 'u1'}) => {
  'view': 'full',
  'id': 'ref1',
  'status': 'accepted',
  'reason': 'Knee stiffness',
  'goals': null,
  'precautions': null,
  'rejection_reason': null,
  'cancel_reason': null,
  'patient': {'user_id': 'p1', 'full_name': 'Sara Ali', 'age': 76},
  'doctor': {'user_id': doctorId, 'full_name': 'Dr. Mona Adel'},
  'physiotherapist': {'user_id': 'f1', 'full_name': 'Omar Hassan'},
  'documents': <Map<String, dynamic>>[],
  'has_plan': false,
  'created_at': '2026-12-20T10:00:00Z',
  'patient_consented_at': null,
  'accepted_at': '2026-12-20T11:00:00Z',
  'closed_at': null,
};

FakeBackend _backend() => FakeBackend()
  ..on('GET', '/profiles/me', (_) => FakeResponse.error(404, 'x'))
  ..on('GET', '/invitations', (_) => const FakeResponse(200, {'items': []}));

FakeBackend _doctorBackend(List<String> scopes) => _backend()
  ..on(
    'GET',
    '/relationships',
    (_) => FakeResponse(200, {
      'items': [
        relationshipJson(scopes: scopes, counterpart: patientCounterpartJson()),
      ],
    }),
  );

Future<void> _openDoctorInstructions(
  WidgetTester tester,
  FakeBackend backend,
) async {
  await pumpApp(
    tester,
    backend: backend,
    storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
  );
  await pushRoute(tester, '/doctor/patients/p1');
  await scrollTo(tester, find.byKey(const Key('section-instructions')));
  await tester.tap(find.byKey(const Key('section-instructions')));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('the patient reads delivered instructions, without edit '
      'buttons', (tester) async {
    final backend = _backend()
      ..on(
        'GET',
        '/patients/u1/instructions',
        (_) => FakeResponse(200, items([instructionJson()])),
      );
    await pumpApp(
      tester,
      backend: backend,
      storage: MemoryTokenStorage(session('a', 'r')),
    );
    await scrollTo(tester, find.byKey(const Key('open-my-instructions')));
    await tester.tap(find.byKey(const Key('open-my-instructions')));
    await tester.pumpAndSettle();

    expect(find.textContaining('Dr. Mona Adel'), findsOneWidget);
    expect(find.text('Instructions for the patient'), findsOneWidget);
    expect(find.textContaining('Walk 20 minutes'), findsOneWidget);
    expect(find.textContaining('Stop if you feel dizzy'), findsOneWidget);
    expect(find.byKey(const Key('revise-i1')), findsNothing);
  });

  testWidgets('Arabic: the instructions screen is right to left', (
    tester,
  ) async {
    final backend = _backend()
      ..on(
        'GET',
        '/patients/u1/instructions',
        (_) => FakeResponse(200, items([instructionJson()])),
      );
    await pumpApp(
      tester,
      backend: backend,
      storage: MemoryTokenStorage(session('a', 'r')),
      languageStore: MemoryLanguageStore('ar'),
    );
    await pushRoute(tester, '/patient/instructions');
    expect(
      directionOf(tester, find.byKey(const Key('instruction-i1'))),
      TextDirection.rtl,
    );
    expect(find.text('تعليمات للمريض'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('the instructions screen in Arabic at 1.5x text has no '
      'overflow', (tester) async {
    final backend = _backend()
      ..on(
        'GET',
        '/patients/u1/instructions',
        (_) => FakeResponse(200, items([instructionJson()])),
      );
    await pumpApp(
      tester,
      backend: backend,
      storage: MemoryTokenStorage(session('a', 'r')),
      languageStore: MemoryLanguageStore('ar'),
      textScale: 1.5,
    );
    await pushRoute(tester, '/patient/instructions');
    expect(tester.takeException(), isNull);
    await expectAccessibleTapTargets(tester);
  });

  testWidgets('a doctor writes a plain-text instruction to the patient; an '
      'empty form is stopped in the app', (tester) async {
    final backend = _doctorBackend(['medical_records'])
      ..on(
        'GET',
        '/patients/p1/instructions',
        (_) => FakeResponse(200, items([])),
      )
      ..on(
        'POST',
        '/patients/p1/instructions',
        (_) => FakeResponse(201, instructionJson(patientId: 'p1')),
      );
    await _openDoctorInstructions(tester, backend);
    expect(find.text('No instructions yet.'), findsOneWidget);

    await tester.tap(find.byKey(const Key('new-instruction')));
    await tester.pumpAndSettle();
    // Without the rehabilitation scope there is no physiotherapist choice.
    expect(find.text('To the physiotherapist'), findsNothing);
    await tester.tap(find.byKey(const Key('save-instruction')));
    await tester.pumpAndSettle();
    expect(find.text('Write at least one field.'), findsOneWidget);
    expect(
      backend
          .calls('/patients/p1/instructions')
          .where((r) => r.method == 'POST'),
      isEmpty,
    );

    await tester.enterText(
      find.byKey(const Key('instruction-patient')),
      'Drink two litres of water a day',
    );
    await tester.tap(find.byKey(const Key('save-instruction')));
    await tester.pumpAndSettle();
    final body =
        backend
                .calls('/patients/p1/instructions')
                .where((r) => r.method == 'POST')
                .single
                .data
            as Map;
    expect(body['recipient'], 'patient');
    expect(body.containsKey('referral_id'), isFalse);
    expect(
      (body['content'] as Map)['patient_instructions'],
      'Drink two litres of water a day',
    );
  });

  testWidgets('with the rehabilitation scope a doctor writes to the '
      'physiotherapist of an accepted referral', (tester) async {
    final backend = _doctorBackend(['rehabilitation'])
      ..on(
        'GET',
        '/patients/p1/instructions',
        (_) => FakeResponse(200, items([])),
      )
      ..on(
        'GET',
        '/patients/p1/referrals',
        (_) => FakeResponse(200, items([_referral()])),
      )
      ..on(
        'POST',
        '/patients/p1/instructions',
        (_) => FakeResponse(
          201,
          instructionJson(recipient: 'physiotherapist', referralId: 'ref1'),
        ),
      );
    await _openDoctorInstructions(tester, backend);
    await tester.tap(find.byKey(const Key('new-instruction')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('To the physiotherapist'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('instruction-referral-ref1')));
    await tester.enterText(
      find.byKey(const Key('instruction-rehab')),
      'No deep squats for two weeks',
    );
    await tester.tap(find.byKey(const Key('save-instruction')));
    await tester.pumpAndSettle();

    final body =
        backend
                .calls('/patients/p1/instructions')
                .where((r) => r.method == 'POST')
                .single
                .data
            as Map;
    expect(body['recipient'], 'physiotherapist');
    expect(body['referral_id'], 'ref1');
    expect(
      (body['content'] as Map)['rehab_instructions'],
      'No deep squats for two weeks',
    );
  });

  testWidgets('editing a delivered instruction sends a new version with the '
      'old text as the starting point', (tester) async {
    final backend = _doctorBackend(['medical_records'])
      ..on(
        'GET',
        '/patients/p1/instructions',
        (_) => FakeResponse(
          200,
          items([instructionJson(patientId: 'p1', withHistory: true)]),
        ),
      )
      ..on(
        'POST',
        '/instructions/i1/versions',
        (_) => FakeResponse(
          201,
          instructionJson(patientId: 'p1', version: 2, withHistory: true),
        ),
      );
    await _openDoctorInstructions(tester, backend);
    expect(find.text('To the patient · Dec 20, 2026'), findsOneWidget);
    await tester.tap(find.byKey(const Key('revise-i1')));
    await tester.pumpAndSettle();
    expect(find.textContaining('replaces the current one'), findsOneWidget);
    await tester.enterText(
      find.byKey(const Key('instruction-patient')),
      'Walk 30 minutes every morning',
    );
    await tester.tap(find.byKey(const Key('save-instruction')));
    await tester.pumpAndSettle();

    final content =
        (backend.calls('/instructions/i1/versions').single.data
                as Map)['content']
            as Map;
    expect(content['patient_instructions'], 'Walk 30 minutes every morning');
    expect(content['precautions'], 'Stop if you feel dizzy');
  });

  testWidgets('the physiotherapist reads instructions on the referral and '
      'cannot write', (tester) async {
    final backend = _backend()
      ..on(
        'GET',
        '/referrals',
        (_) => FakeResponse(200, items([_referral(doctorId: 'd1')])),
      )
      ..on(
        'GET',
        '/referrals/ref1',
        (_) => FakeResponse(200, _referral(doctorId: 'd1')),
      )
      ..on(
        'GET',
        '/referrals/ref1/instructions',
        (_) => FakeResponse(
          200,
          items([
            instructionJson(
              recipient: 'physiotherapist',
              referralId: 'ref1',
              content: {
                'patient_instructions': null,
                'rehab_instructions': 'No deep squats',
              },
            ),
          ]),
        ),
      );
    await pumpApp(
      tester,
      backend: backend,
      storage: MemoryTokenStorage(
        session('a', 'r', role: UserRole.physiotherapist),
      ),
    );
    await pushRoute(tester, '/physiotherapist/referrals');
    await tester.tap(find.byKey(const Key('referral-ref1')));
    await tester.pumpAndSettle();
    await scrollTo(tester, find.byKey(const Key('instruction-i1')));
    expect(find.textContaining('No deep squats'), findsOneWidget);
    expect(find.byKey(const Key('write-instruction')), findsNothing);
    expect(find.byKey(const Key('revise-i1')), findsNothing);
  });
}
