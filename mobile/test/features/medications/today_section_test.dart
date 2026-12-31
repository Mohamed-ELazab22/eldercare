import 'package:eldercare/core/theme/app_colors.dart';
import 'package:eldercare/core/time/clock.dart';
import 'package:eldercare/features/medications/answer_controller.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';
import '../../support/medications_fixtures.dart';
import '../../support/digits.dart';

/// Friday 18 December 2026, 11:00 in Cairo (09:00 UTC).
final _now = DateTime.utc(2026, 12, 18, 9);

final _morning = DateTime.utc(2026, 12, 18, 8, 15); // 10:15 Cairo, in Now
final _nine = DateTime.utc(2026, 12, 18, 7); // 09:00 Cairo, taken
final _afternoon = DateTime.utc(2026, 12, 18, 12); // 14:00, not open yet
final _yesterdayEvening = DateTime.utc(2026, 12, 17, 18); // still open: Overdue
final _yesterdayMorning = DateTime.utc(2026, 12, 17, 6); // answered, hidden

String keyOf(String source, String id, DateTime at) =>
    '$source:$id:${at.toIso8601String()}';

final _morningKey = keyOf('doctor_medication', 'm1', _morning);

class TodayBackend {
  TodayBackend() {
    backend
      ..on(
        'GET',
        '/profiles/me',
        (_) => FakeResponse(200, patientProfileJson()),
      )
      ..on(
        'GET',
        '/me/occurrences',
        (_) => FakeResponse(
          200,
          occurrenceListJson(occurrences, serverTime: _now),
        ),
      )
      ..on('POST', '/adherence/medications', (r) {
        if (failNext > 0) {
          failNext--;
          return FakeResponse.error(503, 'unavailable');
        }
        if (conflict) return FakeResponse.error(409, 'already_answered');
        final body = r.data as Map<String, dynamic>;
        final at = DateTime.parse(body['scheduled_at'] as String);
        final index = occurrences.indexWhere(
          (o) =>
              o['source_id'] == body['source_id'] &&
              DateTime.parse(o['scheduled_at'] as String) == at,
        );
        occurrences[index] = {
          ...occurrences[index],
          'status': body['response'],
          'responded_at': _now.toIso8601String(),
        };
        return FakeResponse(
          201,
          answerJson(
            sourceId: body['source_id'] as String,
            at: at,
            response: body['response'] as String,
            operationId: body['client_operation_id'] as String,
          ),
        );
      });
  }

  final backend = FakeBackend();
  var failNext = 0;
  var conflict = false;

  final occurrences = [
    occurrenceJson(
      at: _yesterdayMorning,
      status: 'taken',
      respondedAt: '2026-12-17T06:05:00Z',
    ),
    occurrenceJson(at: _yesterdayEvening),
    occurrenceJson(at: _morning),
    occurrenceJson(
      sourceId: 'm2',
      name: 'Metformin 500 mg',
      at: _nine,
      status: 'taken',
      respondedAt: '2026-12-18T07:10:00Z',
    ),
    occurrenceJson(
      sourceType: 'personal_reminder',
      sourceId: 'r1',
      name: 'Vitamin D',
      dosage: null,
      at: _afternoon,
    ),
  ];

  /// The bodies of the answers the app sent.
  List<Map<String, dynamic>> get answers => backend
      .calls('/adherence/medications')
      .map((r) => r.data as Map<String, dynamic>)
      .toList();
}

Future<void> openHome(
  WidgetTester tester,
  TodayBackend today, {
  String language = 'en',
  double textScale = 1.0,
  FakeLocalReminders? reminders,
}) async {
  await pumpApp(
    tester,
    backend: today.backend,
    reminders: reminders,
    storage: MemoryTokenStorage(session('a', 'r')),
    textScale: textScale,
    overrides: [clockProvider.overrideWithValue(() => _now)],
  );
  if (language != 'en') await setLanguage(tester, language);
}

Finder tile(String key) => find.byKey(Key('occurrence-$key'));

Finder inTile(String key, Finder finder) =>
    find.descendant(of: tile(key), matching: finder);

/// Text that contains [part], ignoring the narrow space before AM/PM.
Finder textContaining(String part) => find.byWidgetPredicate(
  (w) => w is Text && (w.data?.replaceAll(' ', ' ').contains(part) ?? false),
);

void main() {
  testWidgets("yesterday's open dose is listed, its answered one is not", (
    tester,
  ) async {
    await openHome(tester, TodayBackend());

    expect(find.text("Today's medications"), findsOneWidget);
    // Yesterday's answered dose is not listed; yesterday's open one is.
    expect(
      tile(keyOf('doctor_medication', 'm1', _yesterdayMorning)),
      findsNothing,
    );
    final yesterday = keyOf('doctor_medication', 'm1', _yesterdayEvening);
    expect(inTile(yesterday, find.text('Yesterday')), findsOneWidget);
    // The order (Now, Upcoming, Done) is checked in its own test below.
  });

  testWidgets('each dose shows where it comes from and its state', (
    tester,
  ) async {
    await openHome(tester, TodayBackend());

    expect(inTile(_morningKey, textContaining('10:15 AM')), findsOneWidget);
    expect(inTile(_morningKey, find.text('From your doctor')), findsOneWidget);
    expect(
      inTile(_morningKey, find.byKey(Key('taken-$_morningKey'))),
      findsOneWidget,
    );

    final taken = keyOf('doctor_medication', 'm2', _nine);
    expect(inTile(taken, textContaining('Taken at 9:10 AM')), findsOneWidget);

    final reminder = keyOf('personal_reminder', 'r1', _afternoon);
    await scrollTo(tester, tile(reminder));
    expect(
      inTile(reminder, find.text('Your reminder (not a prescription)')),
      findsOneWidget,
    );
    // Opens one hour before 14:00; at 11:00 it is not answerable yet.
    expect(inTile(reminder, find.text('Upcoming')), findsOneWidget);
    expect(find.byKey(Key('taken-$reminder')), findsNothing);
  });

  testWidgets('Taken waits 5 seconds with Undo, then sends once', (
    tester,
  ) async {
    final today = TodayBackend();
    await openHome(tester, today);

    await scrollTo(tester, find.byKey(Key('taken-$_morningKey')));
    await tester.tap(find.byKey(Key('taken-$_morningKey')));
    await tester.pump();

    expect(find.byKey(Key('undo-$_morningKey')), findsOneWidget);
    expect(
      find.text('Saving in a few seconds. Tap Undo to cancel.'),
      findsOneWidget,
    );
    // The buttons are gone, so a second tap cannot answer again.
    expect(find.byKey(Key('taken-$_morningKey')), findsNothing);
    expect(find.byKey(Key('skipped-$_morningKey')), findsNothing);
    expect(today.answers, isEmpty);

    await tester.pump(undoPeriod);
    await tester.pumpAndSettle();

    expect(today.answers, hasLength(1));
    expect(today.answers.single['response'], 'taken');
    expect(today.answers.single['source_id'], 'm1');
    expect(today.answers.single['scheduled_at'], '2026-12-18T08:15:00.000Z');
    expect(
      inTile(_morningKey, textContaining('Taken at 11:00 AM')),
      findsOneWidget,
    );
  });

  testWidgets('Undo within 5 seconds sends nothing', (tester) async {
    final today = TodayBackend();
    await openHome(tester, today);

    await scrollTo(tester, find.byKey(Key('skipped-$_morningKey')));
    await tester.tap(find.byKey(Key('skipped-$_morningKey')));
    await tester.pump(const Duration(seconds: 2));
    // The group headings put half of this button below the test screen.
    await tester.drag(find.byType(Scrollable).first, const Offset(0, -200));
    await tester.pump();
    await scrollTo(tester, find.byKey(Key('undo-$_morningKey')));
    await tester.tap(find.byKey(Key('undo-$_morningKey')));
    await tester.pump(undoPeriod);
    await tester.pumpAndSettle();

    expect(today.answers, isEmpty);
    expect(find.byKey(Key('taken-$_morningKey')), findsOneWidget);
  });

  testWidgets('going to the background sends a waiting answer at once', (
    tester,
  ) async {
    final today = TodayBackend();
    await openHome(tester, today);

    await scrollTo(tester, find.byKey(Key('taken-$_morningKey')));
    await tester.tap(find.byKey(Key('taken-$_morningKey')));
    await tester.pump();
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
    // Far less than the 5-second Undo period.
    await tester.pump(const Duration(milliseconds: 100));

    expect(today.answers, hasLength(1));
    expect(find.byKey(Key('undo-$_morningKey')), findsNothing);

    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pump(undoPeriod);
    await tester.pumpAndSettle();
    expect(today.answers, hasLength(1)); // not sent a second time
  });

  testWidgets('Now, Overdue, Upcoming and Done, in that order; Now is '
      'highlighted', (tester) async {
    await openHome(tester, TodayBackend());

    double top(String key) => tester.getTopLeft(find.byKey(Key(key))).dy;
    final yesterday =
        'occurrence-${keyOf('doctor_medication', 'm1', _yesterdayEvening)}';
    final morning = 'occurrence-$_morningKey';
    final afternoon =
        'occurrence-${keyOf('personal_reminder', 'r1', _afternoon)}';
    final nine = 'occurrence-${keyOf('doctor_medication', 'm2', _nine)}';
    final order = [
      top('today-group-now'),
      top(morning),
      top('today-group-overdue'),
      top(yesterday),
      top('today-group-upcoming'),
      top(afternoon),
      top('today-group-done'),
      top(nine),
    ];
    expect(order, [...order]..sort());
    Finder heading(String name, String text) => find.descendant(
      of: find.byKey(Key('today-group-$name')),
      matching: find.text(text),
    );
    expect(heading('now', 'Now'), findsOneWidget);
    expect(heading('overdue', 'Overdue'), findsOneWidget);
    expect(heading('upcoming', 'Upcoming'), findsOneWidget);
    expect(heading('done', 'Done'), findsOneWidget);

    BorderSide? side(String key) {
      final card = tester.widget<Card>(
        find.descendant(of: find.byKey(Key(key)), matching: find.byType(Card)),
      );
      return (card.shape as RoundedRectangleBorder?)?.side;
    }

    expect(side(morning)?.width, 2);
    expect(side(afternoon), isNull);
    expect(side(nine), isNull);
  });

  // Phone test review: "١:٠٠" next to "5 mg" on the same card.
  testWidgets('Arabic: times and dosages use the same (Western) digits', (
    tester,
  ) async {
    await openHome(tester, TodayBackend(), language: 'ar');
    expect(arabicIndicTexts(tester), isEmpty);
    expect(inTile(_morningKey, textContaining('10:15')), findsOneWidget);
  });

  // Phone test review: names were English only on the Arabic Home screen.
  group('medicine names in Arabic', () {
    TodayBackend withNames() {
      final today = TodayBackend();
      today.occurrences[2] = occurrenceJson(
        at: _morning,
        name: 'Glucophage',
        nameAr: 'جلوكوفاج',
      ); // linked to the catalog
      return today; // r1 "Vitamin D" is free text: no Arabic name
    }

    testWidgets('Arabic name first, English name smaller underneath', (
      tester,
    ) async {
      await openHome(tester, withNames(), language: 'ar');
      final arabic = tester.widget<Text>(
        inTile(_morningKey, find.text('جلوكوفاج')),
      );
      final english = tester.widget<Text>(
        inTile(_morningKey, find.text('Glucophage')),
      );
      expect(english.style!.fontSize!, lessThan(arabic.style!.fontSize!));
      expect(
        tester.getTopLeft(inTile(_morningKey, find.text('Glucophage'))).dy,
        greaterThan(
          tester.getTopLeft(inTile(_morningKey, find.text('جلوكوفاج'))).dy,
        ),
      );
      // Free text keeps the entered name.
      final reminder = keyOf('personal_reminder', 'r1', _afternoon);
      expect(inTile(reminder, find.text('Vitamin D')), findsOneWidget);
    });

    testWidgets('English: the English name only', (tester) async {
      await openHome(tester, withNames());
      expect(inTile(_morningKey, find.text('Glucophage')), findsOneWidget);
      expect(find.text('جلوكوفاج'), findsNothing);
    });
  });

  // Item 1 follow-up: a dose more than 2 hours late is Overdue, in the
  // warning colour, with its time and "ask your doctor before taking it".
  group('overdue doses', () {
    // 11:00 Cairo. 08:30 is 2.5 hours late, 09:30 is 1.5 hours late.
    final late = DateTime.utc(2026, 12, 18, 6, 30);
    final recent = DateTime.utc(2026, 12, 18, 7, 30);
    final lateKey = keyOf('doctor_medication', 'm7', late);
    final recentKey = keyOf('doctor_medication', 'm8', recent);
    TodayBackend withLate() => TodayBackend()
      ..occurrences.addAll([
        occurrenceJson(sourceId: 'm7', name: 'Marevan', at: late),
        occurrenceJson(sourceId: 'm8', name: 'Concor', at: recent),
      ]);
    Finder inGroup(String name, Finder f) =>
        find.descendant(of: find.byKey(Key('today-group-$name')), matching: f);

    testWidgets('more than 2 hours late: Overdue, with the time, the note '
        'and the answer buttons', (tester) async {
      await openHome(tester, withLate());
      double top(Finder f) => tester.getTopLeft(f).dy;
      final overdueTop = top(find.byKey(const Key('today-group-overdue')));
      final upcomingTop = top(find.byKey(const Key('today-group-upcoming')));
      expect(top(tile(lateKey)), inExclusiveRange(overdueTop, upcomingTop));
      expect(
        inTile(
          lateKey,
          textContaining(
            'Was due at 8:30 AM. Ask your doctor before taking it.',
          ),
        ),
        findsOneWidget,
      );
      expect(find.byKey(Key('taken-$lateKey')), findsOneWidget);
      expect(find.byKey(Key('skipped-$lateKey')), findsOneWidget);
      final card = tester.widget<Card>(
        find.descendant(of: tile(lateKey), matching: find.byType(Card)),
      );
      expect(
        (card.shape! as RoundedRectangleBorder).side.color,
        AppColors.warning,
      );
      final heading = tester.widget<Text>(
        inGroup('overdue', find.text('Overdue')),
      );
      expect(heading.style!.color, AppColors.warning);
    });

    testWidgets('less than 2 hours late: still Now, no note', (tester) async {
      await openHome(tester, withLate());
      double top(Finder f) => tester.getTopLeft(f).dy;
      expect(
        top(tile(recentKey)),
        lessThan(top(find.byKey(const Key('today-group-overdue')))),
      );
      expect(find.byKey(Key('overdue-note-$recentKey')), findsNothing);
    });

    testWidgets('Arabic: فات ميعادها and the Arabic note', (tester) async {
      await openHome(tester, withLate(), language: 'ar');
      expect(find.text('فات ميعادها'), findsOneWidget);
      expect(inTile(lateKey, textContaining('دكتورك قبل ما')), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  });

  testWidgets('Arabic group headings', (tester) async {
    await openHome(tester, TodayBackend(), language: 'ar');
    expect(find.text('دلوقتي'), findsOneWidget);
    expect(find.text('الجاية'), findsOneWidget);
    expect(find.text('خلصت'), findsOneWidget);
  });

  testWidgets('an empty group has no heading', (tester) async {
    final today = TodayBackend();
    today.occurrences.removeWhere((o) => o['status'] != 'due');
    await openHome(tester, today);
    expect(find.byKey(const Key('today-group-now')), findsOneWidget);
    expect(find.byKey(const Key('today-group-done')), findsNothing);
  });

  // Phone test review (2026-12-25): a dose later today must never be offered
  // as due now.
  testWidgets(
    'a dose three hours ahead is Upcoming and has no answer buttons',
    (tester) async {
      await openHome(tester, TodayBackend());
      final later = keyOf(
        'personal_reminder',
        'r1',
        _afternoon,
      ); // 14:00, now 11:00
      expect(_afternoon.difference(_now), const Duration(hours: 3));
      expect(
        find.descendant(
          of: find.byKey(const Key('today-group-now')),
          matching: tile(later),
        ),
        findsNothing,
      );
      double top(Finder f) => tester.getTopLeft(f).dy;
      expect(
        top(tile(later)),
        greaterThan(top(find.byKey(const Key('today-group-upcoming')))),
      );
      expect(find.byKey(Key('taken-$later')), findsNothing);
      expect(find.byKey(Key('skipped-$later')), findsNothing);
      // The open 10:15 dose does have them.
      expect(find.byKey(Key('taken-$_morningKey')), findsOneWidget);
    },
  );

  // The phone test ran at 22:55, not 10:55: every dose of the day was in the
  // past and still inside its 24-hour answer window (SRS 6.5 rule 4). They
  // can still be answered, but those more than 2 hours late are Overdue
  // (rule 4a), and there is no Upcoming group.
  testWidgets('late evening: late doses are Overdue, still answerable', (
    tester,
  ) async {
    final evening = DateTime.utc(2026, 12, 18, 20, 55); // 22:55 Cairo
    final today = TodayBackend();
    await pumpApp(
      tester,
      backend: today.backend,
      storage: MemoryTokenStorage(session('a', 'r')),
      overrides: [clockProvider.overrideWithValue(() => evening)],
    );
    expect(find.byKey(const Key('today-group-now')), findsNothing);
    expect(find.byKey(const Key('today-group-overdue')), findsOneWidget);
    expect(find.byKey(const Key('today-group-upcoming')), findsNothing);
    final afternoon = keyOf('personal_reminder', 'r1', _afternoon);
    expect(find.byKey(Key('taken-$afternoon')), findsOneWidget);
    expect(inTile(afternoon, find.text('Yesterday')), findsNothing);
  });

  // Found on the Redmi: a reminder added after Home was loaded was missing
  // when the app was opened from its notification.
  final iron = occurrenceJson(
    sourceType: 'personal_reminder',
    sourceId: 'r9',
    name: 'Iron',
    at: DateTime.utc(2026, 12, 18, 5), // 07:00 Cairo, first in the list
  );

  testWidgets('back in the front: doses added meanwhile appear', (
    tester,
  ) async {
    final today = TodayBackend();
    await openHome(tester, today);
    today.occurrences.add(iron);
    expect(find.text('Iron'), findsNothing);

    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
    await tester.pump();
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pumpAndSettle();

    expect(find.text('Iron'), findsOneWidget);
  });

  testWidgets('a tapped notification reloads the doses', (tester) async {
    final today = TodayBackend();
    final reminders = FakeLocalReminders();
    await openHome(tester, today, reminders: reminders);
    today.occurrences.add(iron);
    expect(find.text('Iron'), findsNothing);

    reminders.tapNotification();
    await tester.pumpAndSettle();

    expect(find.text('Iron'), findsOneWidget);
  });

  group('a tapped notification shows its dose at the top', () {
    Finder inCard(Finder finder) => find.descendant(
      of: find.byKey(const Key('asked-now')),
      matching: finder,
    );

    testWidgets('only that dose, with its buttons, and not listed twice', (
      tester,
    ) async {
      final reminders = FakeLocalReminders();
      await openHome(tester, TodayBackend(), reminders: reminders);
      expect(find.byKey(const Key('asked-now')), findsNothing);

      reminders.tapNotification(_morningKey);
      await tester.pumpAndSettle();

      expect(inCard(find.text('Medication due now')), findsOneWidget);
      expect(inCard(find.byKey(Key('taken-$_morningKey'))), findsOneWidget);
      expect(inCard(find.byKey(Key('skipped-$_morningKey'))), findsOneWidget);
      expect(inCard(find.byKey(Key('later-$_morningKey'))), findsOneWidget);
      // Yesterday's open dose is at another time: it stays under "Now".
      final yesterday = keyOf('doctor_medication', 'm1', _yesterdayEvening);
      expect(inCard(tile(yesterday)), findsNothing);
      expect(tile(_morningKey), findsOneWidget); // only in the card
      // The card is above everything else on Home.
      expect(
        tester.getTopLeft(find.byKey(const Key('asked-now'))).dy,
        lessThan(tester.getTopLeft(find.byKey(const Key('greeting'))).dy),
      );
      await scrollTo(tester, tile(yesterday));
      expect(tile(yesterday), findsOneWidget);
    });

    testWidgets('doses at exactly the same time are shown together', (
      tester,
    ) async {
      final today = TodayBackend();
      today.occurrences.add(
        occurrenceJson(sourceId: 'm3', name: 'Aspirin', at: _morning),
      );
      final reminders = FakeLocalReminders();
      await openHome(tester, today, reminders: reminders);

      reminders.tapNotification(_morningKey);
      await tester.pumpAndSettle();

      expect(inCard(find.text('Amlodipine 5 mg')), findsOneWidget);
      expect(inCard(find.text('Aspirin')), findsOneWidget);
    });

    testWidgets('an answered or unknown dose: Home as usual', (tester) async {
      final reminders = FakeLocalReminders();
      await openHome(tester, TodayBackend(), reminders: reminders);

      reminders.tapNotification(keyOf('doctor_medication', 'm2', _nine));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('asked-now')), findsNothing);

      reminders.tapNotification('doctor_medication:gone:2026-12-18T06:00:00Z');
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('asked-now')), findsNothing);
      expect(find.byKey(const Key('today-group-now')), findsOneWidget);
    });

    testWidgets('answering in the card moves the dose to Done', (tester) async {
      final today = TodayBackend();
      final reminders = FakeLocalReminders();
      await openHome(tester, today, reminders: reminders);
      reminders.tapNotification(_morningKey);
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(Key('taken-$_morningKey')));
      await tester.pump(undoPeriod);
      await tester.pumpAndSettle();

      expect(today.answers, hasLength(1));
      expect(find.byKey(const Key('asked-now')), findsNothing);
      expect(
        tester.getTopLeft(tile(_morningKey)).dy,
        greaterThan(
          tester.getTopLeft(find.byKey(const Key('today-group-done'))).dy,
        ),
      );
    });

    testWidgets('the close button hides the card', (tester) async {
      final reminders = FakeLocalReminders();
      await openHome(tester, TodayBackend(), reminders: reminders);
      reminders.tapNotification(_morningKey);
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('asked-now-close')));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('asked-now')), findsNothing);
      expect(tile(_morningKey), findsOneWidget); // back under "Now"
    });

    testWidgets('the app started by a notification shows the card', (
      tester,
    ) async {
      final reminders = FakeLocalReminders()..launchedWith = _morningKey;
      await openHome(tester, TodayBackend(), reminders: reminders);
      await tester.pumpAndSettle();

      expect(inCard(find.byKey(Key('taken-$_morningKey'))), findsOneWidget);
    });

    testWidgets('a tap on another screen leads back to Home', (tester) async {
      final reminders = FakeLocalReminders();
      await openHome(tester, TodayBackend(), reminders: reminders);
      await tester.tap(find.byKey(const Key('nav-/profile')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('greeting')), findsNothing);

      reminders.tapNotification(_morningKey);
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('asked-now')), findsOneWidget);
    });

    testWidgets('Arabic title', (tester) async {
      final reminders = FakeLocalReminders();
      await openHome(
        tester,
        TodayBackend(),
        language: 'ar',
        reminders: reminders,
      );
      reminders.tapNotification(_morningKey);
      await tester.pumpAndSettle();
      expect(inCard(find.text('الدوا المطلوب دلوقتي')), findsOneWidget);
    });
  });

  testWidgets('a failed answer is retried with the same operation id', (
    tester,
  ) async {
    final today = TodayBackend()..failNext = 1;
    await openHome(tester, today);

    await scrollTo(tester, find.byKey(Key('taken-$_morningKey')));
    await tester.tap(find.byKey(Key('taken-$_morningKey')));
    await tester.pump(undoPeriod);
    await tester.pumpAndSettle();

    expect(textContaining('Not saved:'), findsOneWidget);
    await scrollTo(tester, find.byKey(Key('retry-$_morningKey')));
    await scrollTo(tester, find.byKey(Key('retry-$_morningKey')));
    await tester.tap(find.byKey(Key('retry-$_morningKey')));
    await tester.pumpAndSettle();

    final [first, second] = today.answers;
    expect(second['client_operation_id'], first['client_operation_id']);
    expect(inTile(_morningKey, textContaining('Taken at')), findsOneWidget);
  });

  testWidgets('already answered elsewhere: the list reloads', (tester) async {
    final today = TodayBackend()..conflict = true;
    await openHome(tester, today);
    final loadsBefore = today.backend.calls('/me/occurrences').length;

    await scrollTo(tester, find.byKey(Key('taken-$_morningKey')));
    await tester.tap(find.byKey(Key('taken-$_morningKey')));
    await tester.pump(undoPeriod);
    await tester.pumpAndSettle();

    expect(today.backend.calls('/me/occurrences').length, loadsBefore + 1);
  });

  testWidgets('no doses today: an empty state', (tester) async {
    final today = TodayBackend()..occurrences.clear();
    await openHome(tester, today);

    expect(find.text('Nothing to take today.'), findsOneWidget);
  });

  testWidgets('a failed load shows an error with retry', (tester) async {
    final today = TodayBackend();
    var fail = true;
    today.backend.on(
      'GET',
      '/me/occurrences',
      (_) => fail
          ? FakeResponse.error(500, 'internal_error')
          : FakeResponse(200, occurrenceListJson(today.occurrences)),
    );
    await openHome(tester, today);

    expect(find.byKey(const Key('today-retry')), findsOneWidget);
    fail = false;
    await tester.tap(find.byKey(const Key('today-retry')));
    await tester.pumpAndSettle();

    expect(find.byKey(Key('taken-$_morningKey')), findsOneWidget);
  });

  // Found on the Redmi: with the server unreachable, a reload kept the old
  // list and showed no error.
  testWidgets('a failed reload: error above the old list, Try again recovers', (
    tester,
  ) async {
    final today = TodayBackend();
    var fail = false;
    today.backend.on(
      'GET',
      '/me/occurrences',
      (_) => fail
          ? FakeResponse.error(503, 'unavailable')
          : FakeResponse(
              200,
              occurrenceListJson(today.occurrences, serverTime: _now),
            ),
    );
    await openHome(tester, today);
    expect(find.byKey(const Key('today-error')), findsNothing);

    fail = true;
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('today-error')), findsOneWidget);
    expect(find.byKey(Key('taken-$_morningKey')), findsOneWidget); // old list
    expect(
      tester.getTopLeft(find.byKey(const Key('today-error'))).dy,
      lessThan(tester.getTopLeft(find.byKey(const Key('today-group-now'))).dy),
    );

    fail = false;
    await tester.tap(find.byKey(const Key('today-retry')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('today-error')), findsNothing);
    expect(find.byKey(Key('taken-$_morningKey')), findsOneWidget);
  });

  testWidgets('Arabic: right to left and Arabic buttons', (tester) async {
    await openHome(tester, TodayBackend(), language: 'ar');

    expect(find.text('أدوية النهارده'), findsOneWidget);
    final taken = find.byKey(Key('taken-$_morningKey'));
    expect(directionOf(tester, taken), TextDirection.rtl);
    expect(
      find.descendant(of: taken, matching: find.text('خدته')),
      findsOneWidget,
    );
  });

  for (final language in ['en', 'ar']) {
    testWidgets('large text (1.5x) has no overflow, $language', (tester) async {
      await openHome(
        tester,
        TodayBackend(),
        language: language,
        textScale: 1.5,
      );
      await scrollTo(
        tester,
        tile(keyOf('personal_reminder', 'r1', _afternoon)),
      );

      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('tap targets are large enough and labelled', (tester) async {
    await openHome(tester, TodayBackend());

    await expectAccessibleTapTargets(tester);
  });
}
