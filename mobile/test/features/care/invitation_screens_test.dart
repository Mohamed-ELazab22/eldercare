import 'package:dio/dio.dart' show RequestOptions;
import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/core/text/bidi.dart';
import 'package:flutter/services.dart' show SystemChannels;
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/care_fixtures.dart';
import '../../support/fake_backend.dart';

/// A backend for the invitation screens. Created invitations are added to the
/// list that GET /invitations returns.
FakeBackend invitationBackend() {
  final backend = FakeBackend();
  final created = <Map<String, dynamic>>[];
  backend.on('GET', '/profiles/me', (_) => FakeResponse.error(404, 'x'));
  backend.on(
    'GET',
    '/relationships',
    (_) => const FakeResponse(200, {'items': []}),
  );
  backend.on(
    'GET',
    '/invitations',
    (_) => FakeResponse(200, {'items': created}),
  );
  backend.on('POST', '/invitations', (RequestOptions r) {
    final body = r.data as Map;
    final invitation = invitationJson(
      id: 'i${created.length + 1}',
      scopes: (body['proposed_scopes'] as List?)?.cast<String>(),
    );
    created.insert(0, invitation);
    return FakeResponse(201, invitation);
  });
  backend.on('POST', '/invitations/i1/cancel', (_) {
    created.first['status'] = 'cancelled';
    return FakeResponse(200, created.first);
  });
  return backend;
}

Future<void> open(
  WidgetTester tester,
  FakeBackend backend,
  UserRole role,
  String screen, {
  double textScale = 1.0,
}) async {
  await pumpApp(
    tester,
    backend: backend,
    storage: MemoryTokenStorage(session('a', 'r', role: role)),
    textScale: textScale,
  );
  await pushRoute(tester, '/${role.apiName}/$screen');
}

void main() {
  group('invite screen', () {
    testWidgets('a patient chooses scopes and gets a code to give the doctor', (
      tester,
    ) async {
      final backend = invitationBackend();
      await open(tester, backend, UserRole.patient, 'invite');

      await tester.tap(find.byKey(const Key('scope-medications')));
      await tester.tap(find.byKey(const Key('scope-medical_records')));
      await tester.pumpAndSettle();
      await scrollTo(tester, find.byKey(const Key('create-code')));
      await tester.tap(find.byKey(const Key('create-code')));
      await tester.pumpAndSettle();

      final post = backend.requests.firstWhere(
        (r) => r.method == 'POST' && r.path == '/invitations',
      );
      expect(post.data, {
        'proposed_scopes': ['medical_records', 'medications'],
      });
      expect(find.text('ABCD-EFGH'), findsOneWidget); // the new code card
      String? copied;
      tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
        SystemChannels.platform,
        (call) async {
          if (call.method == 'Clipboard.setData') {
            copied = (call.arguments as Map)['text'] as String;
          }
          return null;
        },
      );
      addTearDown(
        () => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
          SystemChannels.platform,
          null,
        ),
      );
      await scrollTo(tester, find.byKey(const Key('copy-code')));
      await tester.tap(find.byKey(const Key('copy-code')));
      await tester.pumpAndSettle();
      expect(copied, 'ABCD-EFGH');
      expect(find.text('Code copied'), findsOneWidget);
      await scrollTo(tester, find.byKey(const Key('open-invitation-i1')));
      expect(
        find.descendant(
          of: find.byKey(const Key('open-invitation-i1')),
          matching: find.text('ABCD-EFGH'),
        ),
        findsOneWidget,
      );
    });

    testWidgets('a doctor creates a code without choosing scopes', (
      tester,
    ) async {
      final backend = invitationBackend();
      await open(tester, backend, UserRole.doctor, 'invite');

      expect(find.byKey(const Key('scope-documents')), findsNothing);
      await tester.tap(find.byKey(const Key('create-code')));
      await tester.pumpAndSettle();

      final post = backend.requests.firstWhere(
        (r) => r.method == 'POST' && r.path == '/invitations',
      );
      expect(post.data, <String, dynamic>{});
      expect(find.byKey(const Key('code-card')), findsOneWidget);
    });

    testWidgets('a doctor with an incomplete profile sees why it failed', (
      tester,
    ) async {
      final backend = invitationBackend();
      backend.on(
        'POST',
        '/invitations',
        (_) => FakeResponse.error(403, 'profile_incomplete'),
      );
      await open(tester, backend, UserRole.doctor, 'invite');

      await tester.tap(find.byKey(const Key('create-code')));
      await tester.pumpAndSettle();

      expect(find.text('Complete your profile first.'), findsOneWidget);
      expect(find.byKey(const Key('code-card')), findsNothing);
    });

    testWidgets('an open invitation can be cancelled after confirming', (
      tester,
    ) async {
      final backend = invitationBackend();
      await open(tester, backend, UserRole.patient, 'invite');
      await scrollTo(tester, find.byKey(const Key('create-code')));
      await tester.tap(find.byKey(const Key('create-code')));
      await tester.pumpAndSettle();

      final cancel = find.byKey(const Key('cancel-invitation-i1'));
      await scrollTo(tester, cancel);
      await tester.tap(cancel);
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('confirm-cancel-invitation')));
      await tester.pumpAndSettle();

      expect(backend.calls('/invitations/i1/cancel'), hasLength(1));
      expect(find.text('Invitation cancelled'), findsOneWidget);
      expect(find.byKey(const Key('open-invitation-i1')), findsNothing);
      expect(find.byKey(const Key('code-card')), findsNothing);
    });
  });

  group('enter code screen', () {
    FakeBackend codeBackend({bool fromDoctor = true, List<String>? scopes}) {
      final backend = invitationBackend();
      backend.on(
        'POST',
        '/invitations/preview',
        (_) => FakeResponse(
          200,
          previewJson(fromDoctor: fromDoctor, scopes: scopes),
        ),
      );
      backend.on(
        'POST',
        '/invitations/accept',
        (_) => FakeResponse(201, relationshipJson()),
      );
      backend.on('POST', '/invitations/reject', (_) => const FakeResponse(204));
      return backend;
    }

    Future<void> enterCode(WidgetTester tester, String code) async {
      await tester.enterText(find.byKey(const Key('code-field')), code);
      await tester.tap(find.byKey(const Key('check-code')));
      await tester.pumpAndSettle();
    }

    Future<void> tapVisible(WidgetTester tester, String key) async {
      await scrollTo(tester, find.byKey(Key(key)));
      await tester.tap(find.byKey(Key(key)));
      await tester.pumpAndSettle();
    }

    testWidgets('a badly typed code is caught before calling the server', (
      tester,
    ) async {
      final backend = codeBackend();
      await open(tester, backend, UserRole.patient, 'enter-code');

      await enterCode(tester, 'ABC0-EFGH');

      expect(
        find.text('Enter the 8-character code, for example ABCD-EFGH.'),
        findsOneWidget,
      );
      expect(backend.calls('/invitations/preview'), isEmpty);
    });

    testWidgets('a patient sees the doctor, chooses scopes and accepts', (
      tester,
    ) async {
      final backend = codeBackend();
      await open(tester, backend, UserRole.patient, 'enter-code');

      await enterCode(tester, 'abcd efgh'); // normalized before sending

      expect(backend.calls('/invitations/preview').single.data, {
        'code': 'ABCD-EFGH',
      });
      expect(find.text('Dr. Mona Adel'), findsOneWidget);
      expect(find.text('Doctor'), findsOneWidget);
      expect(find.text('Geriatrics'), findsOneWidget);
      expect(find.byKey(const Key('demo-badge')), findsOneWidget);

      await tapVisible(tester, 'scope-documents');
      await tapVisible(tester, 'accept-invitation');

      expect(backend.calls('/invitations/accept').single.data, {
        'code': 'ABCD-EFGH',
        'scopes': ['documents'],
      });
      expect(
        find.text(
          'You are now connected with ${isolatedPart('Dr. Mona Adel')}.',
        ),
        findsOneWidget,
      );
      expect(find.byKey(const Key('code-field')), findsNothing); // closed
    });

    testWidgets('a doctor sees only the patient name and the shared scopes', (
      tester,
    ) async {
      final backend = codeBackend(
        fromDoctor: false,
        scopes: ['medications', 'medical_records'],
      );
      await open(tester, backend, UserRole.doctor, 'enter-code');

      await enterCode(tester, 'ABCD-EFGH');

      expect(find.text('Sara Ali'), findsOneWidget);
      expect(find.text('The patient will share:'), findsOneWidget);
      expect(find.text('Medical records'), findsOneWidget);
      expect(find.text('Medications'), findsOneWidget);
      expect(find.byKey(const Key('scope-documents')), findsNothing);
      expect(find.byKey(const Key('demo-badge')), findsNothing);

      await tapVisible(tester, 'accept-invitation');

      expect(backend.calls('/invitations/accept').single.data, {
        'code': 'ABCD-EFGH',
      });
    });

    testWidgets('a doctor is told when the patient shares nothing yet', (
      tester,
    ) async {
      await open(
        tester,
        codeBackend(fromDoctor: false),
        UserRole.doctor,
        'enter-code',
      );
      await enterCode(tester, 'ABCD-EFGH');

      expect(
        find.text('The patient has not chosen to share anything yet.'),
        findsOneWidget,
      );
    });

    testWidgets('server errors are shown in the app language', (tester) async {
      final backend = codeBackend();
      backend.on(
        'POST',
        '/invitations/preview',
        (_) => FakeResponse.error(410, 'invitation_expired'),
      );
      await open(tester, backend, UserRole.patient, 'enter-code');

      await enterCode(tester, 'ABCD-EFGH');

      expect(
        find.text('This code has expired. Ask for a new one.'),
        findsOneWidget,
      );
      expect(find.byKey(const Key('invitation-preview')), findsNothing);
    });

    testWidgets('rejecting asks first, then closes', (tester) async {
      final backend = codeBackend();
      await open(tester, backend, UserRole.patient, 'enter-code');
      await enterCode(tester, 'ABCD-EFGH');

      await tapVisible(tester, 'reject-invitation');
      await tester.tap(find.byKey(const Key('confirm-no')));
      await tester.pumpAndSettle();
      expect(backend.calls('/invitations/reject'), isEmpty);

      await tapVisible(tester, 'reject-invitation');
      await tester.tap(find.byKey(const Key('confirm-reject')));
      await tester.pumpAndSettle();

      expect(backend.calls('/invitations/reject').single.data, {
        'code': 'ABCD-EFGH',
      });
      expect(find.text('Invitation rejected'), findsOneWidget);
      expect(find.byKey(const Key('code-field')), findsNothing);
    });

    testWidgets('changing the code hides the old preview', (tester) async {
      await open(tester, codeBackend(), UserRole.patient, 'enter-code');
      await enterCode(tester, 'ABCD-EFGH');
      expect(find.byKey(const Key('invitation-preview')), findsOneWidget);

      await tester.enterText(find.byKey(const Key('code-field')), 'ABCD-EFGJ');
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('invitation-preview')), findsNothing);
      expect(find.byKey(const Key('accept-invitation')), findsNothing);
    });
  });

  group('layout', () {
    for (final language in ['en', 'ar']) {
      testWidgets('invite and enter-code screens: large text, $language', (
        tester,
      ) async {
        final backend = invitationBackend();
        backend.on(
          'POST',
          '/invitations/preview',
          (_) => FakeResponse(200, previewJson()),
        );
        await open(tester, backend, UserRole.patient, 'invite', textScale: 1.5);
        await setLanguage(tester, language);
        await scrollTo(tester, find.byKey(const Key('create-code')));
        await tester.tap(find.byKey(const Key('create-code')));
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull);
        await expectAccessibleTapTargets(tester);

        await pushRoute(tester, '/patient/enter-code');
        await tester.enterText(find.byKey(const Key('code-field')), 'ABCDEFGH');
        await tester.tap(find.byKey(const Key('check-code')));
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull);
        expect(
          directionOf(tester, find.byKey(const Key('invitation-preview'))),
          language == 'ar' ? TextDirection.rtl : TextDirection.ltr,
        );
        await expectAccessibleTapTargets(tester);
      });
    }
  });
}
