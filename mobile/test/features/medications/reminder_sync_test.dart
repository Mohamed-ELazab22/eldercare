import 'package:eldercare/app.dart';
import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/core/routing/app_router.dart';
import 'package:eldercare/core/time/clock.dart';
import 'package:eldercare/features/auth/auth_controller.dart';
import 'package:eldercare/features/medications/answer_controller.dart';
import 'package:eldercare/features/medications/local_reminders.dart';
import 'package:eldercare/features/medications/reminder_planner.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';
import '../../support/medications_fixtures.dart';

/// Friday 18 December 2026, 11:00 in Cairo (09:00 UTC).
final _now = DateTime.utc(2026, 12, 18, 9);
final _past = DateTime.utc(2026, 12, 18, 6); // 08:00 Cairo, answerable
final _evening = DateTime.utc(2026, 12, 18, 18); // 20:00 Cairo
final _tomorrow = DateTime.utc(2026, 12, 19, 6);
final _farAway = DateTime.utc(2026, 12, 22, 6); // beyond 72 hours

String keyOf(String id, DateTime at, [String type = 'doctor_medication']) =>
    '$type:$id:${at.toIso8601String()}';

class SyncBackend {
  SyncBackend() {
    backend
      ..on(
        'GET',
        '/profiles/me',
        (_) => FakeResponse(200, patientProfileJson()),
      )
      ..on(
        'GET',
        '/me/occurrences',
        (_) => FakeResponse(200, occurrenceListJson(occurrences)),
      )
      ..on(
        'GET',
        '/me/exercise-occurrences',
        (_) => exercisesFail
            ? FakeResponse.error(503, 'unavailable')
            : FakeResponse(200, {
                'items': exercises,
                'timezone': 'Africa/Cairo',
                'server_time': _now.toIso8601String(),
              }),
      )
      ..on('POST', '/auth/logout', (_) => const FakeResponse(204))
      ..on(
        'POST',
        '/adherence/medications',
        (r) => FakeResponse(
          201,
          answerJson(
            at: _past,
            operationId: (r.data as Map)['client_operation_id'] as String,
          ),
        ),
      );
  }

  final backend = FakeBackend();
  final reminders = FakeLocalReminders();
  final exercises = <Map<String, dynamic>>[];
  var exercisesFail = false;
  final occurrences = [
    occurrenceJson(at: _past),
    occurrenceJson(at: _evening),
    occurrenceJson(
      sourceType: 'personal_reminder',
      sourceId: 'r1',
      name: 'Vitamin D',
      at: _tomorrow,
    ),
    occurrenceJson(at: _farAway),
  ];
}

Future<void> start(
  WidgetTester tester,
  SyncBackend sync, {
  UserRole role = UserRole.patient,
  String language = 'en',
}) async {
  await pumpApp(
    tester,
    backend: sync.backend,
    storage: MemoryTokenStorage(session('a', 'r', role: role)),
    reminders: sync.reminders,
    overrides: [clockProvider.overrideWithValue(() => _now)],
  );
  if (language != 'en') await setLanguage(tester, language);
}

Map<String, dynamic> exerciseJson(DateTime at, {String status = 'due'}) => {
  'exercise_id': 'e1',
  'referral_id': 'ref1',
  'scheduled_at': at.toIso8601String(),
  'name': 'Sit to stand',
  'status': status,
  'opens_at': at.subtract(const Duration(hours: 1)).toIso8601String(),
  'closes_at': at.add(const Duration(hours: 2)).toIso8601String(),
};

final _exerciseAt = DateTime.utc(2026, 12, 18, 14); // 16:00 Cairo
final _exerciseKey = 'exercise:e1:${_exerciseAt.toIso8601String()}';

Future<void> resume(WidgetTester tester) async {
  tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
  tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
  await tester.pumpAndSettle();
}

ProviderContainer containerOf(WidgetTester tester) =>
    ProviderScope.containerOf(tester.element(find.byType(ElderCareApp)));

void main() {
  testWidgets('a signed-in patient gets reminders for the next 72 hours', (
    tester,
  ) async {
    final sync = SyncBackend();
    await start(tester, sync);

    expect(sync.reminders.scheduled, {
      reminderId(keyOf('m1', _evening)): _evening,
      reminderId(keyOf('r1', _tomorrow, 'personal_reminder')): _tomorrow,
    });
    // Each notification carries its dose (never shown), so a tap can show
    // which dose it was for.
    expect(
      sync.reminders.payloads[reminderId(keyOf('m1', _evening))],
      keyOf('m1', _evening),
    );
    // The window asked for: from now, 72 hours on.
    final windowCall = sync.backend
        .calls('/me/occurrences')
        .firstWhere((r) => r.queryParameters['from'] == _now.toIso8601String());
    expect(
      windowCall.queryParameters['to'],
      _now.add(reminderWindow).toIso8601String(),
    );
  });

  testWidgets('the notification text is generic, never a medication name', (
    tester,
  ) async {
    final sync = SyncBackend();
    await start(tester, sync);

    for (final text in sync.reminders.texts.values) {
      expect(text.title, 'Time for your medication');
      expect(text.body, 'Tap to open ElderCare.');
      expect('${text.title} ${text.body}', isNot(contains('Amlodipine')));
      expect('${text.title} ${text.body}', isNot(contains('Vitamin')));
    }
  });

  testWidgets('Arabic app language: Arabic notification text', (tester) async {
    final sync = SyncBackend();
    await start(tester, sync, language: 'ar');
    // A refresh after the language change (for example on resume).
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pumpAndSettle();

    expect(sync.reminders.texts.values.last.title, 'جه ميعاد دواك');
  });

  testWidgets('exact alarms refused: reminders are scheduled inexact', (
    tester,
  ) async {
    final sync = SyncBackend()..reminders.exactAllowed = false;
    await start(tester, sync);

    expect(sync.reminders.scheduled, isNotEmpty);
    expect(sync.reminders.exactFlags.values, everyElement(isFalse));
  });

  testWidgets('on resume, a dose no longer due loses its reminder', (
    tester,
  ) async {
    final sync = SyncBackend();
    await start(tester, sync);
    final evening = reminderId(keyOf('m1', _evening));
    expect(sync.reminders.scheduled, contains(evening));

    // The doctor stopped the medication (no more occurrences after now).
    sync.occurrences.removeWhere(
      (o) => o['scheduled_at'] == _evening.toIso8601String(),
    );
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pumpAndSettle();

    expect(sync.reminders.scheduled, isNot(contains(evening)));
    expect(sync.reminders.scheduled, hasLength(1));
  });

  testWidgets('logout cancels every reminder', (tester) async {
    final sync = SyncBackend();
    await start(tester, sync);
    expect(sync.reminders.scheduled, isNotEmpty);

    await containerOf(tester).read(authControllerProvider.notifier).logout();
    await tester.pumpAndSettle();

    expect(sync.reminders.cancelAllCalls, greaterThanOrEqualTo(1));
    expect(sync.reminders.scheduled, isEmpty);
  });

  testWidgets('a doctor gets no reminders', (tester) async {
    final sync = SyncBackend();
    sync.backend.on('GET', '/profiles/me', (_) => FakeResponse.error(404, 'x'));
    await start(tester, sync, role: UserRole.doctor);

    expect(sync.reminders.scheduled, isEmpty);
    expect(sync.backend.calls('/me/occurrences'), isEmpty);
  });

  testWidgets('Remind me later: one notification 15 minutes later, '
      'nothing sent to the server', (tester) async {
    final sync = SyncBackend();
    await start(tester, sync);
    final key = keyOf('m1', _past);

    // M16: Noor's card is taller, so the button may start below the screen.
    await scrollTo(tester, find.byKey(Key('later-$key')));
    await tester.tap(find.byKey(Key('later-$key')));
    await tester.pumpAndSettle();

    expect(
      sync.reminders.scheduled[remindLaterId(key)],
      _now.add(remindLaterDelay),
    );
    expect(sync.reminders.payloads[remindLaterId(key)], key);
    expect(
      find.byWidgetPredicate(
        (w) =>
            w is Text &&
            w.data?.replaceAll(' ', ' ') ==
                'We will remind you again at 11:15 AM.',
      ),
      findsOneWidget,
    );
    expect(sync.backend.calls('/adherence/medications'), isEmpty);
    // A later refresh keeps it.
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pumpAndSettle();
    expect(sync.reminders.scheduled, contains(remindLaterId(key)));
  });

  testWidgets('answering cancels that dose\'s "Remind me later"', (
    tester,
  ) async {
    final sync = SyncBackend();
    await start(tester, sync);
    final key = keyOf('m1', _past);
    await scrollTo(tester, find.byKey(Key('later-$key')));
    await tester.tap(find.byKey(Key('later-$key')));
    await tester.pumpAndSettle();

    await scrollTo(tester, find.byKey(Key('taken-$key')));
    await tester.tap(find.byKey(Key('taken-$key')));
    await tester.pump(undoPeriod);
    await tester.pumpAndSettle();

    expect(sync.reminders.scheduled, isNot(contains(remindLaterId(key))));
  });

  group('exercise reminders (M12)', () {
    testWidgets('planned with the doses, with their own generic text and '
        'channel', (tester) async {
      final sync = SyncBackend();
      sync.exercises.add(exerciseJson(_exerciseAt));
      await start(tester, sync);

      final id = reminderId(_exerciseKey);
      expect(sync.reminders.scheduled[id], _exerciseAt);
      expect(sync.reminders.payloads[id], _exerciseKey);
      final text = sync.reminders.texts[id]!;
      expect(text.channelId, exerciseChannelId);
      expect(text.title, 'Time for your exercises');
      expect(text.body, 'Tap to open ElderCare.');
      expect(text.channelName, 'Exercise reminders');
      expect('${text.title} ${text.body}', isNot(contains('Sit to stand')));
      // Doses keep their own channel and text.
      final dose = sync.reminders.texts[reminderId(keyOf('m1', _evening))]!;
      expect(dose.channelId, medicationChannelId);
      expect(dose.title, 'Time for your medication');
      // The same window as the doses (Home's assistant asks for a shorter
      // one of its own).
      final windows = sync.backend
          .calls('/me/exercise-occurrences')
          .map((r) => (r.queryParameters['from'], r.queryParameters['to']));
      expect(
        windows,
        contains((
          _now.toIso8601String(),
          _now.add(reminderWindow).toIso8601String(),
        )),
      );
    });

    testWidgets('Arabic: «ميعاد تمارينك»', (tester) async {
      final sync = SyncBackend();
      sync.exercises.add(exerciseJson(_exerciseAt));
      await start(tester, sync, language: 'ar');
      await resume(tester);

      final text = sync.reminders.texts[reminderId(_exerciseKey)]!;
      expect(text.title, 'ميعاد تمارينك');
      expect(text.channelName, 'تذكيرات التمارين');
    });

    testWidgets('an exercise done early loses its reminder; doses stay', (
      tester,
    ) async {
      final sync = SyncBackend();
      sync.exercises.add(exerciseJson(_exerciseAt));
      await start(tester, sync);
      expect(sync.reminders.scheduled, contains(reminderId(_exerciseKey)));

      sync.exercises
        ..clear()
        ..add(exerciseJson(_exerciseAt, status: 'completed'));
      await resume(tester);

      expect(
        sync.reminders.scheduled,
        isNot(contains(reminderId(_exerciseKey))),
      );
      expect(sync.reminders.scheduled, hasLength(2)); // the two doses
    });

    testWidgets('exercise times cannot be loaded: every reminder is kept', (
      tester,
    ) async {
      final sync = SyncBackend();
      sync.exercises.add(exerciseJson(_exerciseAt));
      await start(tester, sync);
      final before = Map.of(sync.reminders.scheduled);
      expect(before, hasLength(3));

      sync.exercisesFail = true;
      sync.occurrences.clear(); // would cancel the doses if it were used
      await resume(tester);

      expect(sync.reminders.scheduled, before);
    });

    testWidgets('a doctor never loads exercise times', (tester) async {
      final sync = SyncBackend();
      sync.backend.on(
        'GET',
        '/profiles/me',
        (_) => FakeResponse.error(404, 'x'),
      );
      await start(tester, sync, role: UserRole.doctor);

      expect(sync.backend.calls('/me/exercise-occurrences'), isEmpty);
    });

    testWidgets('tapping an exercise reminder opens My rehabilitation', (
      tester,
    ) async {
      final sync = SyncBackend();
      sync.backend.on(
        'GET',
        '/referrals',
        (_) => const FakeResponse(200, {'items': []}),
      );
      await start(tester, sync);

      sync.reminders.tapNotification(_exerciseKey);
      await tester.pumpAndSettle();

      final router = containerOf(tester).read(routerProvider);
      expect(
        router.routerDelegate.currentConfiguration.uri.path,
        '/patient/rehabilitation',
      );
      // No "Medication due now" card is left behind for it.
      expect(find.byKey(const Key('asked-now')), findsNothing);
    });
  });
}
