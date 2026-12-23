import 'package:eldercare/core/time/clock.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';
import '../../support/medications_fixtures.dart';
import '../../support/records_fixtures.dart' show items;
import '../../support/safety_fixtures.dart';

/// Friday 18 December 2026, 11:00 in Cairo.
final _now = DateTime.utc(2026, 12, 18, 9);

class RemindersBackend {
  RemindersBackend({List<Map<String, dynamic>>? initial}) {
    reminders = initial ?? [reminderJson()];
    backend
      ..on(
        'GET',
        '/profiles/me',
        (_) => FakeResponse(200, patientProfileJson()),
      )
      ..on(
        'GET',
        '/patients/u1/medications',
        (_) => FakeResponse(200, items([])),
      )
      ..on(
        'GET',
        '/personal-reminders',
        (_) => FakeResponse(200, items(reminders)),
      )
      ..on('POST', '/personal-reminders', (r) {
        final body = r.data as Map<String, dynamic>;
        final created = reminderJson(
          id: 'r9',
          name: body['medication_name'] as String,
          schedule: body['schedule'] as Map<String, dynamic>,
          shared: body['shared_with_doctors'] as bool,
        );
        reminders.insert(0, created);
        return FakeResponse(201, created);
      })
      ..on('PATCH', '/personal-reminders/r1', (r) {
        final body = r.data as Map<String, dynamic>;
        final updated = reminderJson(
          shared: body['shared_with_doctors'] as bool? ?? false,
        );
        reminders[0] = updated;
        return FakeResponse(200, updated);
      })
      ..on('DELETE', '/personal-reminders/r1', (_) {
        reminders.removeWhere((r) => r['id'] == 'r1');
        return const FakeResponse(204);
      });
  }

  final backend = FakeBackend();
  late final List<Map<String, dynamic>> reminders;
}

/// Opens My medications, then the add form (or the reminder [editId]).
Future<void> openForm(
  WidgetTester tester,
  RemindersBackend reminders, {
  String? editId,
  String language = 'en',
  double textScale = 1.0,
}) async {
  await pumpApp(
    tester,
    backend: reminders.backend,
    storage: MemoryTokenStorage(session('a', 'r')),
    textScale: textScale,
    overrides: [clockProvider.overrideWithValue(() => _now)],
  );
  if (language != 'en') await setLanguage(tester, language);
  await scrollTo(tester, find.byKey(const Key('open-my-medications')));
  await tester.tap(find.byKey(const Key('open-my-medications')));
  await tester.pumpAndSettle();
  if (editId == null) {
    await tester.tap(find.byKey(const Key('add-reminder')));
  } else {
    await scrollTo(tester, find.byKey(Key('reminder-$editId')));
    await tester.tap(find.byKey(Key('reminder-$editId')));
  }
  await tester.pumpAndSettle();
}

/// Adds the time picker's initial time (08:00).
Future<void> addEightOClock(WidgetTester tester) async {
  await scrollTo(tester, find.byKey(const Key('add-time')));
  await tester.tap(find.byKey(const Key('add-time')));
  await tester.pumpAndSettle();
  await tester.tap(find.text('OK'));
  await tester.pumpAndSettle();
}

Future<void> save(WidgetTester tester) async {
  await scrollTo(tester, find.byKey(const Key('save-record')));
  await tester.tap(find.byKey(const Key('save-record')));
  await tester.pumpAndSettle();
}

/// Text that contains [part], ignoring the narrow space before AM/PM.
Finder textContaining(String part) => find.byWidgetPredicate(
  (w) => w is Text && (w.data?.replaceAll(' ', ' ').contains(part) ?? false),
);

void main() {
  testWidgets('the form says a reminder is not a prescription', (tester) async {
    await openForm(tester, RemindersBackend());

    expect(find.text('Add reminder'), findsWidgets);
    expect(
      find.text(
        'This is your own reminder. It is not a prescription, '
        'and no doctor has checked it.',
      ),
      findsOneWidget,
    );
  });

  testWidgets('empty form: name and time are required', (tester) async {
    final reminders = RemindersBackend();
    await openForm(tester, reminders);

    await save(tester);

    await scrollTo(tester, find.byKey(const Key('schedule-error')));
    expect(find.text('Add at least one time.'), findsOneWidget);
    // Back to the top, where the name field is.
    await tester.fling(find.byType(ListView).last, const Offset(0, 3000), 5000);
    await tester.pumpAndSettle();
    expect(find.text('This field is required'), findsOneWidget);
    expect(
      reminders.backend
          .calls('/personal-reminders')
          .where((r) => r.method == 'POST'),
      isEmpty,
    );
  });

  testWidgets('add: sends the reminder and shows it in the list', (
    tester,
  ) async {
    final reminders = RemindersBackend(initial: []);
    await openForm(tester, reminders);

    await tester.enterText(find.byKey(const Key('reminder-name')), 'Omega 3');
    await addEightOClock(tester);
    await scrollTo(tester, find.byKey(const Key('share-with-doctors')));
    await tester.tap(find.byKey(const Key('share-with-doctors')));
    await tester.pumpAndSettle();
    await save(tester);

    final post = reminders.backend
        .calls('/personal-reminders')
        .singleWhere((r) => r.method == 'POST');
    expect(post.data, {
      'medication_name': 'Omega 3',
      'dosage_note': null,
      'schedule': {
        'kind': 'fixed_times',
        'times': ['08:00'],
        'days_of_week': [1, 2, 3, 4, 5, 6, 7],
        'start_date': '2026-12-18', // today in Cairo
        'end_date': null,
      },
      'shared_with_doctors': true,
    });
    expect(find.text('Omega 3'), findsOneWidget);
    expect(find.text('Shared with your doctors'), findsOneWidget);
  });

  testWidgets('preview: next reminders in the profile time zone', (
    tester,
  ) async {
    await openForm(tester, RemindersBackend());

    await addEightOClock(tester);
    await scrollTo(tester, find.byKey(const Key('next-reminders')));

    // 08:00 today has passed at 11:00, so the first is tomorrow.
    expect(textContaining('Sat, Dec 19 · 8:00 AM'), findsOneWidget);
    expect(textContaining('Sun, Dec 20 · 8:00 AM'), findsOneWidget);
    expect(textContaining('Mon, Dec 21 · 8:00 AM'), findsOneWidget);
    expect(
      find.text('Times follow your profile time zone (Africa/Cairo).'),
      findsOneWidget,
    );
  });

  testWidgets('weekdays: switching off every day needs a chosen day', (
    tester,
  ) async {
    await openForm(tester, RemindersBackend());
    await tester.enterText(find.byKey(const Key('reminder-name')), 'Omega 3');
    await addEightOClock(tester);

    await scrollTo(tester, find.byKey(const Key('every-day')));
    await tester.tap(find.byKey(const Key('every-day')));
    await tester.pumpAndSettle();
    await save(tester);

    await scrollTo(tester, find.byKey(const Key('schedule-error')));
    expect(find.text('Choose at least one day.'), findsOneWidget);

    await scrollTo(tester, find.byKey(const Key('day-1')));
    await tester.tap(find.byKey(const Key('day-1'))); // Monday
    await tester.pumpAndSettle();
    await scrollTo(tester, find.byKey(const Key('next-reminders')));
    expect(textContaining('Mon, Dec 21 · 8:00 AM'), findsOneWidget);
    expect(textContaining('Mon, Dec 28 · 8:00 AM'), findsOneWidget);
  });

  testWidgets('as needed: no times, no preview, an explanation', (
    tester,
  ) async {
    await openForm(tester, RemindersBackend());

    await tester.tap(find.text('As needed'));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('add-time')), findsNothing);
    expect(find.byKey(const Key('next-reminders')), findsNothing);
    expect(
      find.text('No reminders are sent for an as-needed medication.'),
      findsOneWidget,
    );
  });

  testWidgets('edit: only the changed field is sent', (tester) async {
    final reminders = RemindersBackend();
    await openForm(tester, reminders, editId: 'r1');

    expect(find.text('Edit reminder'), findsOneWidget);
    expect(find.text('Vitamin D'), findsOneWidget);
    await scrollTo(tester, find.byKey(const Key('share-with-doctors')));
    await tester.tap(find.byKey(const Key('share-with-doctors')));
    await tester.pumpAndSettle();
    await save(tester);

    expect(reminders.backend.calls('/personal-reminders/r1').single.data, {
      'shared_with_doctors': true,
    });
    expect(find.text('Shared with your doctors'), findsOneWidget);
  });

  testWidgets('edit without changes sends nothing', (tester) async {
    final reminders = RemindersBackend();
    await openForm(tester, reminders, editId: 'r1');

    await save(tester);

    expect(reminders.backend.calls('/personal-reminders/r1'), isEmpty);
    expect(find.text('My medications'), findsOneWidget);
  });

  testWidgets('delete asks first, then removes the reminder', (tester) async {
    final reminders = RemindersBackend();
    await openForm(tester, reminders, editId: 'r1');

    await scrollTo(tester, find.byKey(const Key('delete-reminder')));
    await tester.tap(find.byKey(const Key('delete-reminder')));
    await tester.pumpAndSettle();
    expect(
      find.text(
        'Delete this reminder? Its future reminders stop. '
        'Answers you already recorded are kept.',
      ),
      findsOneWidget,
    );
    await tester.tap(find.byKey(const Key('confirm-delete-reminder')));
    await tester.pumpAndSettle();

    expect(
      reminders.backend.calls('/personal-reminders/r1').single.method,
      'DELETE',
    );
    expect(find.text('Reminder deleted'), findsOneWidget);
    expect(find.text('You have not added any reminders.'), findsOneWidget);
  });

  testWidgets('a server error is shown in the form', (tester) async {
    final reminders = RemindersBackend();
    reminders.backend.on(
      'POST',
      '/personal-reminders',
      (_) => FakeResponse.error(422, 'end_date_in_past'),
    );
    await openForm(tester, reminders);

    await tester.enterText(find.byKey(const Key('reminder-name')), 'Omega 3');
    await addEightOClock(tester);
    await save(tester);

    expect(find.text('The end date cannot be in the past.'), findsOneWidget);
    expect(find.text('Add reminder'), findsWidgets); // still on the form
  });

  testWidgets('Arabic: right to left and Arabic notice', (tester) async {
    await openForm(tester, RemindersBackend(), language: 'ar');

    final notice = find.byKey(const Key('not-prescription-notice'));
    expect(directionOf(tester, notice), TextDirection.rtl);
    expect(
      find.text('هذا تذكير شخصي، وليس وصفة طبية، ولم يراجعه أي طبيب.'),
      findsOneWidget,
    );
  });

  for (final language in ['en', 'ar']) {
    testWidgets('large text (1.5x) has no overflow, $language', (tester) async {
      await openForm(
        tester,
        RemindersBackend(),
        editId: 'r1',
        language: language,
        textScale: 1.5,
      );
      await scrollTo(tester, find.byKey(const Key('delete-reminder')));

      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('tap targets are large enough and labelled', (tester) async {
    await openForm(tester, RemindersBackend(), editId: 'r1');

    await expectAccessibleTapTargets(tester);
  });

  group('link to a medicine from the list', () {
    Map<String, dynamic> lastBody(RemindersBackend reminders, String method) =>
        reminders.backend.requests.lastWhere((r) => r.method == method).data
            as Map<String, dynamic>;

    RemindersBackend withCatalog({List<Map<String, dynamic>>? initial}) =>
        RemindersBackend(initial: initial)
          ..backend.on(
            'GET',
            '/catalog/search',
            (_) => FakeResponse(200, {
              'query': 'x',
              'items': [matchJson(productJson(), confident: true)],
            }),
          );

    Future<void> tapInForm(WidgetTester tester, String key) async {
      await scrollTo(tester, find.byKey(Key(key)));
      await tester.ensureVisible(find.byKey(Key(key)));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(Key(key)));
      await tester.pumpAndSettle();
    }

    testWidgets('is optional, explained, and sent when chosen', (tester) async {
      final reminders = withCatalog();
      await openForm(tester, reminders);
      await scrollTo(tester, find.byKey(const Key('choose-link')));
      expect(
        find.textContaining('it is included when your doctors check'),
        findsOneWidget,
      );

      await tapInForm(tester, 'choose-link');
      await tester.enterText(
        find.byKey(const Key('medicine-search')),
        'cordarone',
      );
      await tester.pump(const Duration(milliseconds: 400));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('use-free-text')), findsNothing);
      await tester.tap(find.byKey(const Key('confirm-medicine')));
      await tester.pumpAndSettle();

      await addEightOClock(tester);
      await save(tester);
      final body = lastBody(reminders, 'POST');
      expect(body['catalog_product_id'], 'cat-cordarone');
      expect(body['medication_name'], 'Cordarone'); // the name was empty
    });

    testWidgets('removing it sends null and nothing else', (tester) async {
      final reminders = withCatalog(
        initial: [reminderJson(product: productJson())],
      );
      await openForm(tester, reminders, editId: 'r1');
      await tapInForm(tester, 'remove-link');
      await save(tester);

      expect(lastBody(reminders, 'PATCH'), {'catalog_product_id': null});
    });

    testWidgets('a changed name asks to check the link', (tester) async {
      await openForm(
        tester,
        withCatalog(initial: [reminderJson(product: productJson())]),
        editId: 'r1',
      );
      expect(find.byKey(const Key('link-may-be-wrong')), findsNothing);

      await tester.enterText(find.byKey(const Key('reminder-name')), 'Aspirin');
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('link-may-be-wrong')), findsOneWidget);
    });
  });
}
