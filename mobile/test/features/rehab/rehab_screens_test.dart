import 'dart:typed_data';

import 'package:eldercare/core/auth/session.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/care_fixtures.dart';
import '../../support/fake_backend.dart';
import '../../support/medications_fixtures.dart' show scheduleJson;
import '../../support/records_fixtures.dart' show items;

/// The signed-in user is always u1 (patient, doctor or physiotherapist).
Map<String, dynamic> _person(String id, String name) => {
  'user_id': id,
  'full_name': name,
};

Map<String, dynamic> _doc(String id, String title, String status) => {
  'document_id': id,
  'title': title,
  'mime_type': 'application/pdf',
  'status': status,
};

Map<String, dynamic> referralJson({
  String status = 'accepted',
  bool hasPlan = true,
  String doctorId = 'd1',
  String physioId = 'f1',
  String patientId = 'u1',
  List<Map<String, dynamic>>? documents = const [],
}) => {
  'view': 'full',
  'id': 'ref1',
  'status': status,
  'reason': 'Knee stiffness after surgery',
  'goals': 'Walk without a cane',
  'precautions': null,
  'rejection_reason': null,
  'cancel_reason': null,
  'patient': {..._person(patientId, 'Sara Ali'), 'age': 76},
  'doctor': _person(doctorId, 'Dr. Mona Adel'),
  'physiotherapist': _person(physioId, 'Omar Hassan'),
  'documents': documents,
  'has_plan': hasPlan,
  'created_at': '2026-12-20T10:00:00Z',
  'patient_consented_at': null,
  'accepted_at': null,
  'closed_at': null,
};

Map<String, dynamic> previewJson() => {
  'view': 'preview',
  'id': 'ref1',
  'status': 'pending',
  'reason': 'Knee stiffness after surgery',
  'goals': null,
  'precautions': null,
  'rejection_reason': null,
  'created_at': '2026-12-20T10:00:00Z',
};

Map<String, dynamic> exerciseJson() => {
  'id': 'e1',
  'name': 'Knee bends',
  'sets': 3,
  'repetitions': 10,
  'hold_seconds': 5,
  'notes': null,
  'schedule': scheduleJson(times: ['10:00']),
  'is_active': true,
  'version': 1,
  'ended_at': null,
};

Map<String, dynamic> planJson() => {
  'id': 'plan1',
  'referral_id': 'ref1',
  'title': 'Knee plan',
  'goals': null,
  'status': 'active',
  'exercises': [exerciseJson()],
  'created_at': '2026-12-20T10:00:00Z',
  'closed_at': null,
};

/// One occurrence that can be answered now.
Map<String, dynamic> occurrencesJson({String status = 'due', int? pain}) {
  final now = DateTime.now().toUtc();
  String at(Duration d) => now.add(d).toIso8601String();
  return {
    'period_start': at(const Duration(hours: -10)),
    'period_end': at(const Duration(hours: 10)),
    'timezone': 'Africa/Cairo',
    'counts': {
      'completed': status == 'completed' ? 1 : 0,
      'skipped': 0,
      'due': status == 'due' ? 1 : 0,
      'not_recorded': 0,
    },
    'items': [
      {
        'exercise_id': 'e1',
        'scheduled_at': at(Duration.zero),
        'schedule_version': 1,
        'name': 'Knee bends',
        'sets': 3,
        'repetitions': 10,
        'hold_seconds': 5,
        'notes': null,
        'status': status,
        'opens_at': at(const Duration(hours: -1)),
        'closes_at': at(const Duration(hours: 1)),
        'pain_level': pain,
        'difficulty': null,
        'high_pain': (pain ?? 0) >= 7,
      },
    ],
  };
}

FakeBackend _backend() => FakeBackend()
  ..on('GET', '/profiles/me', (_) => FakeResponse.error(404, 'x'))
  ..on('GET', '/invitations', (_) => const FakeResponse(200, {'items': []}));

Future<void> _openReferral(WidgetTester tester) async {
  await tester.tap(find.byKey(const Key('referral-ref1')));
  await tester.pumpAndSettle();
}

void main() {
  group('patient', () {
    testWidgets('answers today\'s exercise from My rehabilitation: Done with '
        'difficulty, pain left out', (tester) async {
      final backend = _backend()
        ..on(
          'GET',
          '/patients/u1/referrals',
          (_) => FakeResponse(200, items([referralJson()])),
        )
        ..on(
          'GET',
          '/referrals/ref1/plan/occurrences',
          (_) => FakeResponse(200, occurrencesJson()),
        )
        ..on(
          'POST',
          '/adherence/exercises',
          (_) => const FakeResponse(201, {}),
        );
      await pumpApp(
        tester,
        backend: backend,
        storage: MemoryTokenStorage(session('a', 'r')),
      );
      await scrollTo(tester, find.byKey(const Key('open-my-rehabilitation')));
      await tester.tap(find.byKey(const Key('open-my-rehabilitation')));
      await tester.pumpAndSettle();

      expect(find.text("Today's exercises"), findsOneWidget);
      expect(find.text('Omar Hassan'), findsNothing);
      expect(
        find.text('Physiotherapist: \u2068Omar Hassan\u2069'),
        findsOneWidget,
      );
      await tester.tap(find.byKey(const Key('exercise-done')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('difficulty-hard')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('save-answer')));
      await tester.pumpAndSettle();

      final body = backend.calls('/adherence/exercises').single.data as Map;
      expect(body['response'], 'completed');
      expect(body['difficulty'], 'hard');
      expect(body.containsKey('pain_level'), isFalse);
      expect(body['client_operation_id'], isNotEmpty);
    });

    testWidgets('Not done sends no ratings', (tester) async {
      final backend = _backend()
        ..on(
          'GET',
          '/patients/u1/referrals',
          (_) => FakeResponse(200, items([referralJson()])),
        )
        ..on(
          'GET',
          '/referrals/ref1/plan/occurrences',
          (_) => FakeResponse(200, occurrencesJson()),
        )
        ..on(
          'POST',
          '/adherence/exercises',
          (_) => const FakeResponse(201, {}),
        );
      await pumpApp(
        tester,
        backend: backend,
        storage: MemoryTokenStorage(session('a', 'r')),
      );
      await pushRoute(tester, '/patient/rehabilitation');
      await tester.tap(find.byKey(const Key('exercise-not-done')));
      await tester.pumpAndSettle();

      final body = backend.calls('/adherence/exercises').single.data as Map;
      expect(body['response'], 'skipped');
      expect(body.containsKey('difficulty'), isFalse);
    });

    testWidgets('agrees to a referral and keeps only the ticked documents', (
      tester,
    ) async {
      final awaiting = referralJson(
        status: 'awaiting_patient_consent',
        hasPlan: false,
        documents: [
          _doc('doc-1', 'Knee X-ray', 'proposed'),
          _doc('doc-2', 'Old lab results', 'proposed'),
        ],
      );
      final backend = _backend()
        ..on(
          'GET',
          '/patients/u1/referrals',
          (_) => FakeResponse(200, items([awaiting])),
        )
        ..on('GET', '/referrals/ref1', (_) => FakeResponse(200, awaiting))
        ..on(
          'POST',
          '/referrals/ref1/consent',
          (_) => FakeResponse(200, referralJson(status: 'pending')),
        );
      await pumpApp(
        tester,
        backend: backend,
        storage: MemoryTokenStorage(session('a', 'r')),
      );
      await pushRoute(tester, '/patient/rehabilitation');
      await _openReferral(tester);

      expect(find.text('Do you agree to this referral?'), findsOneWidget);
      expect(find.byKey(const Key('end-referral')), findsNothing);
      await tester.tap(find.byKey(const Key('consent-doc-doc-2')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('consent-referral')));
      await tester.pumpAndSettle();

      final body = backend.calls('/referrals/ref1/consent').single.data as Map;
      expect(body['document_ids'], ['doc-1']);
    });

    testWidgets('ends an accepted referral after confirming', (tester) async {
      final backend = _backend()
        ..on(
          'GET',
          '/patients/u1/referrals',
          (_) => FakeResponse(200, items([referralJson(hasPlan: false)])),
        )
        ..on(
          'GET',
          '/referrals/ref1',
          (_) => FakeResponse(200, referralJson(hasPlan: false)),
        )
        ..on(
          'POST',
          '/referrals/ref1/end',
          (_) => FakeResponse(200, referralJson(status: 'cancelled')),
        );
      await pumpApp(
        tester,
        backend: backend,
        storage: MemoryTokenStorage(session('a', 'r')),
      );
      await pushRoute(tester, '/patient/rehabilitation');
      await _openReferral(tester);

      await tester.tap(find.byKey(const Key('end-referral')));
      await tester.pumpAndSettle();
      expect(backend.calls('/referrals/ref1/end'), isEmpty);
      await tester.tap(find.byKey(const Key('confirm-ok')));
      await tester.pumpAndSettle();
      expect(backend.calls('/referrals/ref1/end'), hasLength(1));
    });

    testWidgets('the rehabilitation screen works in Arabic, right to left', (
      tester,
    ) async {
      final backend = _backend()
        ..on(
          'GET',
          '/patients/u1/referrals',
          (_) => FakeResponse(200, items([referralJson()])),
        )
        ..on(
          'GET',
          '/referrals/ref1/plan/occurrences',
          (_) =>
              FakeResponse(200, occurrencesJson(status: 'completed', pain: 8)),
        );
      await pumpApp(
        tester,
        backend: backend,
        storage: MemoryTokenStorage(session('a', 'r')),
        languageStore: MemoryLanguageStore('ar'),
      );
      await pushRoute(tester, '/patient/rehabilitation');

      expect(
        directionOf(tester, find.byKey(const Key('high-pain'))),
        TextDirection.rtl,
      );
      expect(find.byKey(const Key('exercise-done')), findsNothing);
      expect(tester.takeException(), isNull);
    });

    testWidgets('My rehabilitation in Arabic at 1.5x text has no overflow', (
      tester,
    ) async {
      final backend = _backend()
        ..on(
          'GET',
          '/patients/u1/referrals',
          (_) => FakeResponse(200, items([referralJson()])),
        )
        ..on(
          'GET',
          '/referrals/ref1/plan/occurrences',
          (_) => FakeResponse(200, occurrencesJson()),
        );
      await pumpApp(
        tester,
        backend: backend,
        storage: MemoryTokenStorage(session('a', 'r')),
        languageStore: MemoryLanguageStore('ar'),
        textScale: 1.5,
      );
      await pushRoute(tester, '/patient/rehabilitation');
      await tester.tap(find.byKey(const Key('exercise-done')));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      await expectAccessibleTapTargets(tester);
    });
  });

  group('physiotherapist', () {
    Future<FakeBackend> openAs(
      WidgetTester tester,
      Map<String, dynamic> referral, {
      FakeDocumentFiles? files,
      double textScale = 1.0,
    }) async {
      final backend = _backend()
        ..on('GET', '/referrals', (_) => FakeResponse(200, items([referral])))
        ..on('GET', '/referrals/ref1', (_) => FakeResponse(200, referral))
        ..on(
          'GET',
          '/referrals/ref1/plan',
          (_) => FakeResponse(200, planJson()),
        )
        ..on(
          'GET',
          '/referrals/ref1/plan/occurrences',
          (_) =>
              FakeResponse(200, occurrencesJson(status: 'completed', pain: 8)),
        )
        ..on(
          'GET',
          '/referrals/ref1/reports',
          (_) => FakeResponse(200, items([])),
        );
      await pumpApp(
        tester,
        backend: backend,
        documentFiles: files,
        storage: MemoryTokenStorage(
          session('a', 'r', role: UserRole.physiotherapist),
        ),
        textScale: textScale,
      );
      await tester.tap(find.byKey(const Key('open-referrals')));
      await tester.pumpAndSettle();
      await _openReferral(tester);
      return backend;
    }

    testWidgets('the preview shows no patient; reject asks for a reason', (
      tester,
    ) async {
      final backend = await openAs(tester, previewJson());
      backend.on(
        'POST',
        '/referrals/ref1/reject',
        (_) => FakeResponse(200, {...previewJson(), 'status': 'rejected'}),
      );

      expect(find.textContaining('Limited preview'), findsOneWidget);
      expect(find.textContaining('Sara Ali'), findsNothing);
      expect(find.byKey(const Key('accept-referral')), findsOneWidget);
      await tester.tap(find.byKey(const Key('reject-referral')));
      await tester.pumpAndSettle();
      await tester.enterText(
        find.byKey(const Key('dialog-text')),
        'Fully booked',
      );
      await tester.tap(find.byKey(const Key('dialog-ok')));
      await tester.pumpAndSettle();

      final body = backend.calls('/referrals/ref1/reject').single.data as Map;
      expect(body['reason'], 'Fully booked');
    });

    testWidgets('a refused accept shows the translated message', (
      tester,
    ) async {
      final backend = await openAs(tester, previewJson());
      backend.on(
        'POST',
        '/referrals/ref1/accept',
        (_) => FakeResponse.error(409, 'invalid_transition'),
      );
      await tester.tap(find.byKey(const Key('accept-referral')));
      await tester.pumpAndSettle();
      expect(
        find.text('This referral has changed. Pull down to refresh.'),
        findsOneWidget,
      );
    });

    testWidgets('accepted: sees the patient, high pain, opens a shared '
        'document', (tester) async {
      final files = FakeDocumentFiles();
      final backend = await openAs(
        tester,
        referralJson(
          documents: [
            _doc('doc-1', 'Knee X-ray', 'active'),
            _doc('doc-2', 'Old lab results', 'revoked'),
          ],
        ),
        files: files,
      );
      backend.on(
        'GET',
        '/referrals/ref1/documents/doc-1/download',
        (_) => FakeResponse(200, Uint8List.fromList([37, 80, 68, 70])),
      );

      // The name is isolated so an Arabic name keeps the age on the right side.
      expect(
        find.text('Patient: \u2068Sara Ali\u2069, 76 years'),
        findsOneWidget,
      );
      await tester.tap(find.byKey(const Key('shared-doc-doc-1')));
      await tester.pumpAndSettle();
      expect(files.opened.single.mimeType, 'application/pdf');
      expect(find.text('No longer shared'), findsOneWidget);

      await scrollTo(tester, find.byKey(const Key('high-pain')));
      expect(find.text('Answers, last 7 days'), findsOneWidget);
    });

    testWidgets('the accepted referral at 1.5x text has no overflow', (
      tester,
    ) async {
      await openAs(tester, referralJson(), textScale: 1.5);
      await scrollTo(tester, find.byKey(const Key('high-pain')));
      expect(tester.takeException(), isNull);
    });

    testWidgets('adds an exercise with sets, reps and a schedule', (
      tester,
    ) async {
      final backend = await openAs(tester, referralJson());
      backend.on(
        'POST',
        '/referrals/ref1/plan/exercises',
        (_) => FakeResponse(201, exerciseJson()),
      );
      await scrollTo(tester, find.byKey(const Key('add-exercise')));
      await tester.tap(find.byKey(const Key('add-exercise')));
      await tester.pumpAndSettle();

      await tester.enterText(
        find.byKey(const Key('exercise-name')),
        'Heel raises',
      );
      await tester.enterText(find.byKey(const Key('exercise-reps')), '12');
      await scrollTo(tester, find.byKey(const Key('save-exercise')));
      await tester.tap(find.byKey(const Key('save-exercise')));
      await tester.pumpAndSettle();

      final body =
          backend.calls('/referrals/ref1/plan/exercises').single.data as Map;
      expect(body['name'], 'Heel raises');
      expect(body['sets'], 3);
      expect(body['repetitions'], 12);
      expect(body['hold_seconds'], isNull);
      expect((body['schedule'] as Map)['times'], ['10:00']);
    });
  });

  group('doctor', () {
    FakeBackend doctorBackend(List<String> scopes) => _backend()
      ..on(
        'GET',
        '/relationships',
        (_) => FakeResponse(200, {
          'items': [
            relationshipJson(
              scopes: scopes,
              counterpart: patientCounterpartJson(),
            ),
          ],
        }),
      );

    Future<void> openPatient(WidgetTester tester, FakeBackend backend) async {
      await pumpApp(
        tester,
        backend: backend,
        storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
      );
      await pushRoute(tester, '/doctor/patients/p1');
      await scrollTo(tester, find.byKey(const Key('section-rehabilitation')));
    }

    testWidgets('without the rehabilitation scope the section is locked and '
        'nothing is requested', (tester) async {
      final backend = doctorBackend(['medical_records']);
      await openPatient(tester, backend);
      await tester.tap(find.byKey(const Key('section-rehabilitation')));
      await tester.pumpAndSettle();
      expect(backend.calls('/patients/p1/referrals'), isEmpty);
    });

    testWidgets('sends a referral to a physiotherapist from the directory; '
        'no documents to propose without the documents scope', (tester) async {
      final backend = doctorBackend(['rehabilitation'])
        ..on(
          'GET',
          '/patients/p1/referrals',
          (_) => FakeResponse(
            200,
            items([
              referralJson(
                status: 'awaiting_patient_consent',
                hasPlan: false,
                doctorId: 'u1',
                patientId: 'p1',
                documents: null,
              ),
            ]),
          ),
        )
        ..on(
          'GET',
          '/physiotherapists',
          (_) => FakeResponse(200, {
            'items': [
              {
                'user_id': 'f1',
                'full_name': 'Omar Hassan',
                'specialty': 'orthopedic',
                'demo_institution': 'Demo Clinic',
                'is_demo_account': true,
              },
            ],
            'total': 1,
          }),
        )
        ..on(
          'POST',
          '/patients/p1/referrals',
          (_) => FakeResponse(
            201,
            referralJson(status: 'awaiting_patient_consent'),
          ),
        );
      await openPatient(tester, backend);
      await tester.tap(find.byKey(const Key('section-rehabilitation')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('referral-ref1')), findsOneWidget);

      await tester.tap(find.byKey(const Key('new-referral')));
      await tester.pumpAndSettle();
      expect(find.text('Documents to propose'), findsNothing);

      // Sending without a physiotherapist is stopped in the app.
      await tester.enterText(find.byKey(const Key('referral-reason')), 'Knee');
      await tester.tap(find.byKey(const Key('send-referral')));
      await tester.pumpAndSettle();
      expect(
        backend
            .calls('/patients/p1/referrals')
            .where((r) => r.method == 'POST'),
        isEmpty,
      );

      await tester.tap(find.byKey(const Key('physio-f1')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('send-referral')));
      await tester.pumpAndSettle();

      final post = backend
          .calls('/patients/p1/referrals')
          .where((r) => r.method == 'POST')
          .single;
      final body = post.data as Map;
      expect(body['physiotherapist_id'], 'f1');
      expect(body['reason'], 'Knee');
      expect(body['document_ids'], isEmpty);
    });

    testWidgets('the referring doctor can cancel a pending referral; another '
        'doctor cannot', (tester) async {
      final mine = referralJson(
        status: 'pending',
        hasPlan: false,
        doctorId: 'u1',
        patientId: 'p1',
      );
      final backend = doctorBackend(['rehabilitation'])
        ..on(
          'GET',
          '/patients/p1/referrals',
          (_) => FakeResponse(200, items([mine])),
        )
        ..on('GET', '/referrals/ref1', (_) => FakeResponse(200, mine));
      await openPatient(tester, backend);
      await tester.tap(find.byKey(const Key('section-rehabilitation')));
      await tester.pumpAndSettle();
      await _openReferral(tester);
      expect(find.byKey(const Key('cancel-referral')), findsOneWidget);

      backend.on(
        'GET',
        '/referrals/ref1',
        (_) =>
            FakeResponse(200, {...mine, 'doctor': _person('d9', 'Dr. Other')}),
      );
      await tester.fling(
        find.byType(ListView).last,
        const Offset(0, 400),
        1000,
      );
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('cancel-referral')), findsNothing);
    });
  });
}
