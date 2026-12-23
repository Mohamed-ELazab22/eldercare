import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/features/notifications/notifications_screen.dart';
import 'package:eldercare/features/rehab/referral_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';

Map<String, dynamic> _n(
  String id,
  String type, {
  String? actor = 'Dr. Mona Adel',
  String referenceType = 'referral',
  String referenceId = 'ref1',
  bool read = false,
}) => {
  'id': id,
  'type': type,
  'actor_name': actor,
  'reference_type': referenceType,
  'reference_id': referenceId,
  'is_read': read,
  'read_at': null,
  'created_at': '2026-12-20T10:00:00Z',
};

FakeBackend _backend({
  required List<Map<String, dynamic>> items,
  int unread = 2,
}) => FakeBackend()
  ..on('GET', '/profiles/me', (_) => FakeResponse.error(404, 'x'))
  ..on('GET', '/invitations', (_) => const FakeResponse(200, {'items': []}))
  ..on(
    'GET',
    '/notifications/unread-count',
    (_) => FakeResponse(200, {'unread_count': unread}),
  )
  ..on(
    'GET',
    '/notifications',
    (_) => FakeResponse(200, {'items': items, 'unread_count': unread}),
  )
  ..on('POST', '/notifications/n1/read', (_) => const FakeResponse(200, {}))
  ..on('POST', '/notifications/n2/unread', (_) => const FakeResponse(200, {}))
  ..on(
    'POST',
    '/notifications/read-all',
    (_) => const FakeResponse(200, {'unread_count': 0}),
  );

Future<void> _start(
  WidgetTester tester,
  FakeBackend backend, {
  UserRole role = UserRole.doctor,
}) => pumpApp(
  tester,
  backend: backend,
  storage: MemoryTokenStorage(session('a', 'r', role: role)),
);

Future<void> _openCenter(WidgetTester tester) async {
  await tester.tap(find.byKey(const Key('open-notifications')));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('the bell shows the unread count and opens the center, where '
      'each notification is a sentence without medical details', (
    tester,
  ) async {
    final backend = _backend(
      items: [
        _n('n1', 'referral_accepted', actor: 'Omar Hassan'),
        _n(
          'n2',
          'consent_changed',
          actor: 'Sara Ali',
          read: true,
          referenceType: 'relationship',
        ),
        _n('n3', 'referral_cancelled', actor: null),
      ],
    );
    await _start(tester, backend);

    expect(find.text('2'), findsOneWidget); // the badge
    await _openCenter(tester);

    expect(find.text('Notifications'), findsWidgets);
    expect(
      find.text('\u2068Omar Hassan\u2069 accepted the referral.'),
      findsOneWidget,
    );
    expect(
      find.text('\u2068Sara Ali\u2069 changed what they share with you.'),
      findsOneWidget,
    );
    expect(find.text('A referral was cancelled.'), findsOneWidget);
    final unread = tester.widget<Text>(
      find.text('\u2068Omar Hassan\u2069 accepted the referral.'),
    );
    expect(unread.style?.fontWeight, FontWeight.bold);
    await expectAccessibleTapTargets(tester);
  });

  testWidgets('tapping an unread referral notification marks it read and '
      'opens the referral', (tester) async {
    final backend = _backend(items: [_n('n1', 'referral_received')])
      ..on(
        'GET',
        '/referrals/ref1',
        (_) => FakeResponse.error(403, 'forbidden'),
      );
    await _start(tester, backend, role: UserRole.physiotherapist);
    await _openCenter(tester);

    await tester.tap(find.byKey(const Key('notification-n1')));
    await tester.pumpAndSettle();

    expect(backend.calls('/notifications/n1/read'), hasLength(1));
    expect(find.byType(ReferralScreen), findsOneWidget);
  });

  testWidgets('a patient\'s instruction notification opens My instructions', (
    tester,
  ) async {
    final backend =
        _backend(
          items: [
            _n(
              'n1',
              'instruction_delivered',
              referenceType: 'instruction',
              referenceId: 'i1',
            ),
          ],
        )..on(
          'GET',
          '/patients/u1/instructions',
          (_) => const FakeResponse(200, {'items': []}),
        );
    await _start(tester, backend, role: UserRole.patient);
    await _openCenter(tester);
    await tester.tap(find.byKey(const Key('notification-n1')));
    await tester.pumpAndSettle();

    expect(backend.calls('/patients/u1/instructions'), isNotEmpty);
  });

  testWidgets('mark all as read, and mark one as unread again', (tester) async {
    final backend = _backend(
      items: [
        _n('n1', 'report_created'),
        _n('n2', 'referral_completed', read: true),
      ],
    );
    await _start(tester, backend);
    await _openCenter(tester);

    await tester.tap(find.byKey(const Key('toggle-read-n2')));
    await tester.pumpAndSettle();
    expect(backend.calls('/notifications/n2/unread'), hasLength(1));

    await tester.tap(find.byKey(const Key('mark-all-read')));
    await tester.pumpAndSettle();
    expect(backend.calls('/notifications/read-all'), hasLength(1));
  });

  testWidgets('the count is polled every minute and when the app comes back', (
    tester,
  ) async {
    final backend = _backend(items: const []);
    await _start(tester, backend);
    final first = backend.calls('/notifications/unread-count').length;
    expect(first, greaterThan(0));

    await tester.pump(NotificationBell.pollEvery + const Duration(seconds: 1));
    await tester.pump();
    final afterMinute = backend.calls('/notifications/unread-count').length;
    expect(afterMinute, greaterThan(first));

    // To the background and back, through the states Android goes through.
    for (final state in [
      AppLifecycleState.inactive,
      AppLifecycleState.hidden,
      AppLifecycleState.paused,
      AppLifecycleState.hidden,
      AppLifecycleState.inactive,
      AppLifecycleState.resumed,
    ]) {
      tester.binding.handleAppLifecycleStateChanged(state);
    }
    await tester.pumpAndSettle();
    expect(
      backend.calls('/notifications/unread-count').length,
      greaterThan(afterMinute),
    );
  });

  testWidgets('empty center and a failed load with retry', (tester) async {
    var fail = true;
    final backend = _backend(items: const [], unread: 0)
      ..on('GET', '/notifications', (_) {
        if (fail) return FakeResponse.error(500, 'internal_error');
        return const FakeResponse(200, {'items': [], 'unread_count': 0});
      });
    await _start(tester, backend);
    expect(find.text('0'), findsNothing); // no badge at zero
    await _openCenter(tester);
    expect(find.text('Try again'), findsOneWidget);

    fail = false;
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(find.text('No notifications yet.'), findsOneWidget);
  });

  testWidgets('Arabic: right to left, names isolated', (tester) async {
    final backend = _backend(items: [_n('n1', 'referral_received')]);
    await _start(tester, backend);
    await setLanguage(tester, 'ar');
    await _openCenter(tester);
    final text = find.text('إحالة جديدة من \u2068Dr. Mona Adel\u2069.');
    expect(text, findsOneWidget);
    expect(directionOf(tester, text), TextDirection.rtl);
  });

  testWidgets('large text (1.5x) has no overflow', (tester) async {
    final backend = _backend(
      items: [
        _n('n1', 'referral_awaiting_consent'),
        _n('n2', 'instruction_updated', read: true),
      ],
    );
    await pumpApp(
      tester,
      backend: backend,
      storage: MemoryTokenStorage(session('a', 'r', role: UserRole.patient)),
      textScale: 1.5,
    );
    await _openCenter(tester);
    expect(tester.takeException(), isNull);
  });
}
