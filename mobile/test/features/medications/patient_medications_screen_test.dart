import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/core/text/bidi.dart';
import 'package:eldercare/core/time/clock.dart';
import 'package:eldercare/features/records/records_models.dart'
    show formatApiDate;
import 'package:eldercare/features/safety/medicine_search_screen.dart'
    show searchDelay;
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/care_fixtures.dart';
import '../../support/fake_backend.dart';
import '../../support/medications_fixtures.dart';
import '../../support/records_fixtures.dart' show items;
import '../../support/safety_fixtures.dart';

/// The signed-in doctor is u1; the linked patient is p1.
const _base = '/patients/p1';
final _now = DateTime.utc(2026, 12, 18, 12);

class DoctorMedsBackend {
  DoctorMedsBackend({this.scopes = const ['medical_records', 'medications']}) {
    backend
      ..on('GET', '/profiles/me', (_) => FakeResponse.error(404, 'x'))
      ..on('GET', '/invitations', (_) => const FakeResponse(200, {'items': []}))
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
      )
      ..on('GET', '$_base/medications', (_) => FakeResponse(200, items(meds)))
      ..on(
        'GET',
        '$_base/personal-reminders',
        (_) => FakeResponse(200, items([reminderJson(shared: true)])),
      )
      ..on(
        'GET',
        '$_base/adherence',
        (_) => FakeResponse(
          200,
          adherenceJson(
            totals: countsJson(taken: 9, skipped: 2, notRecorded: 3),
            bySource: [
              sourceSummaryJson(taken: 6, notRecorded: 1),
              sourceSummaryJson(
                sourceType: 'personal_reminder',
                sourceId: 'r1',
                name: 'Vitamin D',
                taken: 3,
                skipped: 2,
                notRecorded: 2,
              ),
            ],
            items: [occurrenceJson(at: DateTime.utc(2026, 12, 18, 6))],
          ),
        ),
      )
      ..on('POST', '$_base/medications', (r) {
        final body = r.data as Map<String, dynamic>;
        final created = medicationJson(
          id: 'm9',
          prescriberId: 'u1',
          prescriberName: 'Dr. Mona Adel',
          name: body['entered_name'] as String? ?? 'Cordarone',
          product: body['catalog_product_id'] == null ? null : productJson(),
          dosage: body['dosage'] as String,
        );
        meds.insert(0, created);
        return FakeResponse(201, created);
      })
      ..on(
        'GET',
        '/catalog/search',
        (r) => FakeResponse(200, {
          'query': 'x',
          'items': r.queryParameters['q'] == 'cordarone'
              ? [matchJson(productJson(), confident: true)]
              : <Object>[],
        }),
      )
      ..on('POST', '$_base/safety-checks', (r) {
        checkRequests.add(r.data as Map<String, dynamic>);
        lastCheck = nextCheck('c${checkRequests.length}');
        return FakeResponse(201, lastCheck);
      })
      ..on('PATCH', '$_base/medications/m1', (r) {
        final body = r.data as Map<String, dynamic>;
        meds[0] = medicationJson(
          prescriberId: 'u1',
          prescriberName: 'Dr. Mona Adel',
          dosage: body['dosage'] as String? ?? '1 tablet',
        );
        return FakeResponse(200, meds[0]);
      })
      ..on('POST', '$_base/medications/m1/stop', (r) {
        meds[0] = medicationJson(
          prescriberId: 'u1',
          prescriberName: 'Dr. Mona Adel',
          state: 'stopped',
          stoppedAt: '2026-12-18T12:00:00Z',
          stoppedReason: (r.data as Map)['reason'] as String?,
        );
        return FakeResponse(200, meds[0]);
      });
  }

  final backend = FakeBackend();
  final List<String> scopes;

  /// What the next safety check answers; ids are c1, c2, ...
  Map<String, dynamic> Function(String id) nextCheck = (id) =>
      checkJson(id: id, findings: [findingJson()]);
  final checkRequests = <Map<String, dynamic>>[];
  Map<String, dynamic> lastCheck = const {};

  /// Accepts decisions on check [id] and records them.
  List<Object?> decisionsOn(String id) {
    final sent = <Object?>[];
    backend.on('POST', '$_base/safety-checks/$id/decision', (r) {
      sent.add(r.data);
      return FakeResponse(200, {
        ...lastCheck,
        'decision': (r.data as Map)['decision'],
      });
    });
    return sent;
  }

  List<Map<String, dynamic>> get saved => [
    for (final r in backend.calls('$_base/medications'))
      if (r.method == 'POST') r.data as Map<String, dynamic>,
  ];
  final meds = [
    medicationJson(prescriberId: 'u1', prescriberName: 'Dr. Mona Adel'),
    medicationJson(
      id: 'm2',
      name: 'Metformin 500 mg',
      prescriberId: 'doc2',
      prescriberName: 'Dr. Omar Hassan',
    ),
    medicationJson(
      id: 'm3',
      name: 'Atorvastatin 20 mg',
      prescriberId: 'u1',
      prescriberName: 'Dr. Mona Adel',
      state: 'stopped',
      stoppedAt: '2026-12-10T10:00:00Z',
    ),
  ];

  List<String> get medicationRequests => [
    for (final r in backend.requests)
      if (r.path.startsWith('$_base/medications') ||
          r.path.startsWith('$_base/personal-reminders') ||
          r.path.startsWith('$_base/adherence'))
        r.path,
  ];
}

Future<void> openPatient(
  WidgetTester tester,
  DoctorMedsBackend doctor, {
  String language = 'en',
  double textScale = 1.0,
}) async {
  await pumpApp(
    tester,
    backend: doctor.backend,
    storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
    textScale: textScale,
    overrides: [clockProvider.overrideWithValue(() => _now)],
  );
  if (language != 'en') await setLanguage(tester, language);
  await scrollTo(tester, find.byKey(const Key('open-my-patients')));
  await tester.tap(find.byKey(const Key('open-my-patients')));
  await tester.pumpAndSettle();
  await scrollTo(tester, find.byKey(const Key('open-patient-r1')));
  await tester.tap(find.byKey(const Key('open-patient-r1')));
  await tester.pumpAndSettle();
}

Future<void> openMedications(
  WidgetTester tester,
  DoctorMedsBackend doctor, {
  String language = 'en',
  double textScale = 1.0,
}) async {
  await openPatient(tester, doctor, language: language, textScale: textScale);
  await scrollTo(tester, find.byKey(const Key('section-medications')));
  await tester.tap(find.byKey(const Key('section-medications')));
  await tester.pumpAndSettle();
}

Future<void> save(WidgetTester tester) async {
  await scrollTo(tester, find.byKey(const Key('save-record')));
  await tester.tap(find.byKey(const Key('save-record')));
  await tester.pumpAndSettle();
}

/// Taps something further down a list.
Future<void> tapKey(WidgetTester tester, String key) async {
  final target = find.byKey(Key(key));
  await scrollTo(tester, target);
  await tester.ensureVisible(target);
  await tester.pumpAndSettle();
  await tester.tap(target);
  await tester.pumpAndSettle();
}

/// Searches for [name] and confirms the pre-selected product, or uses the
/// name as free text.
Future<void> chooseMedicine(
  WidgetTester tester,
  String name, {
  bool freeText = false,
}) async {
  await tester.tap(find.byKey(const Key('choose-medicine')));
  await tester.pumpAndSettle();
  await tester.enterText(find.byKey(const Key('medicine-search')), name);
  await tester.pump(searchDelay);
  await tester.pumpAndSettle();
  if (freeText) {
    // Not in the list -> keep as free text -> the warning.
    await tapKey(tester, 'use-free-text');
    await tapKey(tester, 'keep-free-text');
    await tester.tap(find.byKey(const Key('confirm-free-text')));
  } else {
    await tester.tap(find.byKey(const Key('confirm-medicine')));
  }
  await tester.pumpAndSettle();
}

/// Opens the add form, fills it in, and runs the safety check.
Future<void> fillAndCheck(
  WidgetTester tester, {
  String medicine = 'cordarone',
  bool freeText = false,
}) async {
  await tester.tap(find.byKey(const Key('add-medication')));
  await tester.pumpAndSettle();
  await chooseMedicine(tester, medicine, freeText: freeText);
  await tester.enterText(
    find.byKey(const Key('medication-dosage')),
    '1 tablet',
  );
  await tapKey(tester, 'add-time');
  await tester.tap(find.text('OK'));
  await tester.pumpAndSettle();
  await tapKey(tester, 'run-safety-check');
}

Future<void> giveReason(WidgetTester tester, String reason) async {
  await scrollTo(tester, find.byKey(const Key('proceed-reason')));
  await tester.enterText(find.byKey(const Key('proceed-reason')), reason);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('without the medications scope: locked, nothing requested', (
    tester,
  ) async {
    final doctor = DoctorMedsBackend(scopes: ['medical_records']);
    await openPatient(tester, doctor);

    await scrollTo(tester, find.byKey(const Key('section-medications')));
    expect(
      find.descendant(
        of: find.byKey(const Key('section-medications')),
        matching: find.text('Not shared by the patient'),
      ),
      findsOneWidget,
    );
    await tester.tap(find.byKey(const Key('section-medications')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('doctor-meds-section')), findsNothing);
    expect(doctor.medicationRequests, isEmpty);
  });

  testWidgets('every doctor\'s medications; buttons only on my active ones', (
    tester,
  ) async {
    await openMedications(tester, DoctorMedsBackend());

    expect(find.text('Doctor medications'), findsOneWidget);
    expect(
      find.text('Prescribed by ${isolatedPart('Dr. Mona Adel')}'),
      findsWidgets,
    );
    expect(find.byKey(const Key('edit-medication-m1')), findsOneWidget);
    expect(find.byKey(const Key('stop-medication-m1')), findsOneWidget);

    await scrollTo(tester, find.byKey(const Key('medication-m2')));
    expect(
      find.text('Prescribed by ${isolatedPart('Dr. Omar Hassan')}'),
      findsOneWidget,
    );
    expect(find.byKey(const Key('edit-medication-m2')), findsNothing);
    expect(find.byKey(const Key('stop-medication-m2')), findsNothing);

    await scrollTo(tester, find.byKey(const Key('medication-m3')));
    // My own, but stopped: cannot be changed or restarted.
    expect(find.text('Stopped on Dec 10, 2026'), findsOneWidget);
    expect(find.byKey(const Key('edit-medication-m3')), findsNothing);
  });

  testWidgets('shared reminders and their adherence are labelled unverified', (
    tester,
  ) async {
    await openMedications(tester, DoctorMedsBackend());

    await scrollTo(tester, find.byKey(const Key('shared-reminder-r1')));
    expect(find.text("Patient's own reminders"), findsOneWidget);
    expect(
      find.descendant(
        of: find.byKey(const Key('shared-reminder-r1')),
        matching: find.text('Patient-reported, unverified'),
      ),
      findsOneWidget,
    );

    await scrollTo(tester, find.byKey(const Key('source-r1')));
    expect(
      find.descendant(
        of: find.byKey(const Key('source-r1')),
        matching: find.text('Patient-reported, unverified'),
      ),
      findsOneWidget,
    );
    expect(find.text('Taken 3 · Skipped 2 · Not recorded 2'), findsOneWidget);
  });

  testWidgets('add: choose, check, give a reason, proceed, save', (
    tester,
  ) async {
    final doctor = DoctorMedsBackend();
    final decisions = doctor.decisionsOn('c1');
    await openMedications(tester, doctor);
    await fillAndCheck(tester);

    expect(doctor.checkRequests, [
      {'catalog_product_id': 'cat-cordarone'},
    ]);
    expect(find.text('Severity: Major'), findsOneWidget);
    expect(doctor.saved, isEmpty); // nothing is saved before the decision

    await giveReason(tester, ' INR will be monitored ');
    await tapKey(tester, 'decision-proceed');

    expect(decisions, [
      {'decision': 'proceeded', 'reason': 'INR will be monitored'},
    ]);
    final local = _now.toLocal();
    expect(doctor.saved.single, {
      'catalog_product_id': 'cat-cordarone',
      'dosage': '1 tablet',
      'instructions': null,
      'schedule': {
        'kind': 'fixed_times',
        'times': ['08:00'],
        'days_of_week': [1, 2, 3, 4, 5, 6, 7],
        'start_date': formatApiDate(
          DateTime(local.year, local.month, local.day),
        ),
        'end_date': null,
      },
      'safety_check_id': 'c1',
    });
    // Back on the list, with the product and its ingredients.
    expect(find.text('Saved'), findsOneWidget);
    expect(
      find.text('Linked to: \u2068Cordarone \u2066200 mg\u2069\u2069'),
      findsOneWidget,
    );
  });

  testWidgets('a Major finding: no reason, nothing sent or saved', (
    tester,
  ) async {
    final doctor = DoctorMedsBackend();
    final decisions = doctor.decisionsOn('c1');
    await openMedications(tester, doctor);
    await fillAndCheck(tester);

    await giveReason(tester, '   ');
    await tapKey(tester, 'decision-proceed');

    expect(find.text('This field is required'), findsOneWidget);
    expect(decisions, isEmpty);
    expect(doctor.saved, isEmpty);
  });

  testWidgets('an empty form runs no check and says what is missing', (
    tester,
  ) async {
    final doctor = DoctorMedsBackend();
    await openMedications(tester, doctor);
    await tester.tap(find.byKey(const Key('add-medication')));
    await tester.pumpAndSettle();
    await tapKey(tester, 'run-safety-check');

    expect(doctor.checkRequests, isEmpty);
    expect(
      find.text(
        'Some information is not valid. Check the fields and try again.',
      ),
      findsOneWidget,
    );
    await tester.fling(find.byType(ListView).last, const Offset(0, 3000), 5000);
    await tester.pumpAndSettle();
    expect(find.text('Choose the medicine first.'), findsOneWidget);
  });

  testWidgets('free text is checked too, and saved with the typed name', (
    tester,
  ) async {
    final doctor = DoctorMedsBackend()
      ..nextCheck = (id) => checkJson(
        id: id,
        proposed: {'kind': 'free_text', 'name': 'Herbal mix'},
        gaps: [
          {
            'reason': 'unmapped_medication',
            'proposed': {'kind': 'free_text', 'name': 'Herbal mix'},
          },
        ],
      );
    final decisions = doctor.decisionsOn('c1');
    await openMedications(tester, doctor);
    await fillAndCheck(tester, medicine: 'Herbal mix', freeText: true);

    expect(find.text('Incomplete check: review manually'), findsOneWidget);
    await tapKey(tester, 'decision-proceed');

    expect(doctor.checkRequests, [
      {'entered_name': 'Herbal mix'},
    ]);
    expect(decisions, [
      {'decision': 'proceeded'},
    ]);
    expect(doctor.saved.single['entered_name'], 'Herbal mix');
    expect(doctor.saved.single, isNot(contains('catalog_product_id')));
    expect(doctor.saved.single['safety_check_id'], 'c1');
  });

  testWidgets(
    'a medicine not in the list is checked and saved with the confirmed '
    'ingredients',
    (tester) async {
      final doctor = DoctorMedsBackend()
        ..nextCheck = (id) => checkJson(
          id: id,
          proposed: {
            'kind': 'confirmed_ingredients',
            'name': 'Foreign brand',
            'ingredients': ['Gliclazide'],
            'ingredients_origin': 'ai_suggestion',
          },
        );
      doctor.backend.on(
        'POST',
        '/catalog/ingredient-suggestions',
        (_) => const FakeResponse(200, {
          'query': 'Foreign brand',
          'available': true,
          'label': 'AI suggestion',
          'items': [
            {'id': 'i7', 'name': 'Gliclazide'},
          ],
        }),
      );
      doctor.decisionsOn('c1');
      await openMedications(tester, doctor);
      await tester.tap(find.byKey(const Key('add-medication')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('choose-medicine')));
      await tester.pumpAndSettle();
      await tester.enterText(
        find.byKey(const Key('medicine-search')),
        'Foreign brand',
      );
      await tester.pump(searchDelay);
      await tester.pumpAndSettle();
      await tapKey(tester, 'use-free-text');
      expect(find.text('AI suggestion'), findsOneWidget);
      await tapKey(tester, 'confirm-ingredients');

      expect(find.byKey(const Key('confirmed-ingredients')), findsOneWidget);
      await tester.enterText(
        find.byKey(const Key('medication-dosage')),
        '1 tablet',
      );
      await tapKey(tester, 'add-time');
      await tester.tap(find.text('OK'));
      await tester.pumpAndSettle();
      await tapKey(tester, 'run-safety-check');

      expect(
        find.byKey(const Key('proposed-confirmed-ingredients')),
        findsOneWidget,
      );
      await tapKey(tester, 'decision-proceed');
      expect(doctor.checkRequests, [
        {
          'entered_name': 'Foreign brand',
          'ingredient_ids': ['i7'],
          'ingredients_origin': 'ai_suggestion',
        },
      ]);
      expect(doctor.saved.single['entered_name'], 'Foreign brand');
      expect(doctor.saved.single['ingredient_ids'], ['i7']);
      expect(doctor.saved.single, isNot(contains('catalog_product_id')));
    },
  );

  testWidgets('Modify records it and returns to the filled-in form', (
    tester,
  ) async {
    final doctor = DoctorMedsBackend();
    final decisions = doctor.decisionsOn('c1');
    await openMedications(tester, doctor);
    await fillAndCheck(tester);
    await tapKey(tester, 'decision-modify');

    expect(decisions, [
      {'decision': 'modified'},
    ]);
    await tester.fling(find.byType(ListView).last, const Offset(0, 3000), 5000);
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('chosen-medicine')), findsOneWidget);
    expect(find.text('1 tablet'), findsWidgets);
    expect(doctor.saved, isEmpty);
  });

  testWidgets('Cancel records it, closes the form and saves nothing', (
    tester,
  ) async {
    final doctor = DoctorMedsBackend();
    final decisions = doctor.decisionsOn('c1');
    await openMedications(tester, doctor);
    await fillAndCheck(tester);
    await tapKey(tester, 'decision-cancel');

    expect(decisions, [
      {'decision': 'cancelled'},
    ]);
    expect(find.byKey(const Key('doctor-meds-section')), findsOneWidget);
    expect(doctor.saved, isEmpty);
  });

  testWidgets('a stale check is run again and needs a new decision', (
    tester,
  ) async {
    final doctor = DoctorMedsBackend();
    final first = doctor.decisionsOn('c1');
    final second = doctor.decisionsOn('c2');
    doctor.backend.on('POST', '$_base/medications', (r) {
      final body = r.data as Map<String, dynamic>;
      return body['safety_check_id'] == 'c1'
          ? FakeResponse.error(409, 'safety_check_stale')
          : FakeResponse(201, medicationJson());
    });
    await openMedications(tester, doctor);
    await fillAndCheck(tester);
    await giveReason(tester, 'INR monitored');
    await tapKey(tester, 'decision-proceed');

    expect(first, hasLength(1));
    expect(doctor.checkRequests, hasLength(2));
    expect(find.byKey(const Key('check-run-again')), findsOneWidget);
    // The old reason was for the old result.
    await scrollTo(tester, find.byKey(const Key('proceed-reason')));
    expect(find.text('INR monitored'), findsNothing);

    await giveReason(tester, 'Still needed');
    await tapKey(tester, 'decision-proceed');
    expect(second, [
      {'decision': 'proceeded', 'reason': 'Still needed'},
    ]);
    expect(doctor.saved.last['safety_check_id'], 'c2');
    expect(find.byKey(const Key('doctor-meds-section')), findsOneWidget);
  });

  testWidgets('a failed save can be tried again without a second decision', (
    tester,
  ) async {
    final doctor = DoctorMedsBackend();
    final decisions = doctor.decisionsOn('c1');
    var failures = 1;
    doctor.backend.on(
      'POST',
      '$_base/medications',
      (_) => failures-- > 0
          ? FakeResponse.error(500, 'x')
          : FakeResponse(201, medicationJson()),
    );
    await openMedications(tester, doctor);
    await fillAndCheck(tester);
    await giveReason(tester, 'INR monitored');
    await tapKey(tester, 'decision-proceed');

    expect(find.byKey(const Key('decision-recorded')), findsOneWidget);
    // Final: it can no longer be modified or cancelled.
    expect(find.byKey(const Key('decision-modify')), findsNothing);
    expect(find.byKey(const Key('decision-cancel')), findsNothing);

    await tapKey(tester, 'decision-proceed');
    expect(decisions, hasLength(1));
    expect(doctor.saved, hasLength(2));
    expect(doctor.saved.last['safety_check_id'], 'c1');
    expect(find.byKey(const Key('doctor-meds-section')), findsOneWidget);
  });

  testWidgets('link: only on my free-text medication, with its own check', (
    tester,
  ) async {
    final doctor = DoctorMedsBackend();
    doctor.nextCheck = (id) => checkJson(id: id, gaps: [notCoveredJson()]);
    doctor.decisionsOn('c1');
    doctor.decisionsOn('c2');
    doctor.backend
      ..on(
        'GET',
        '/catalog/search',
        (_) => FakeResponse(200, {
          'query': 'x',
          'items': [matchJson(productJson(), confident: true)],
        }),
      )
      ..on('POST', '$_base/medications/m1/link-product', (_) {
        doctor.meds[0] = medicationJson(
          prescriberId: 'u1',
          prescriberName: 'Dr. Mona Adel',
          product: productJson(),
        );
        return FakeResponse(200, doctor.meds[0]);
      });
    await openMedications(tester, doctor);
    expect(find.byKey(const Key('link-medication-m2')), findsNothing);

    await tapKey(tester, 'link-medication-m1');
    // The search starts with the typed name; free text makes no sense here.
    expect(
      doctor.backend.calls('/catalog/search').last.queryParameters['q'],
      'Amlodipine 5 mg',
    );
    expect(find.byKey(const Key('use-free-text')), findsNothing);
    await tester.tap(find.byKey(const Key('confirm-medicine')));
    await tester.pumpAndSettle();

    // Modify goes back to the search.
    await tapKey(tester, 'decision-modify');
    await tester.tap(find.byKey(const Key('confirm-medicine')));
    await tester.pumpAndSettle();
    await tapKey(tester, 'decision-proceed');

    expect(doctor.checkRequests, [
      for (var i = 0; i < 2; i++)
        {'catalog_product_id': 'cat-cordarone', 'medication_id': 'm1'},
    ]);
    expect(
      doctor.backend.calls('$_base/medications/m1/link-product').single.data,
      {'catalog_product_id': 'cat-cordarone', 'safety_check_id': 'c2'},
    );
    expect(find.text('Medication linked'), findsOneWidget);
    // Once only.
    expect(find.byKey(const Key('edit-medication-m1')), findsOneWidget);
    expect(find.byKey(const Key('link-medication-m1')), findsNothing);
  });

  testWidgets('edit: the name is fixed; only the changed dosage is sent', (
    tester,
  ) async {
    final doctor = DoctorMedsBackend();
    await openMedications(tester, doctor);

    await tester.tap(find.byKey(const Key('edit-medication-m1')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('medication-name')), findsNothing);
    expect(find.byKey(const Key('medication-name-fixed')), findsOneWidget);

    await tester.enterText(
      find.byKey(const Key('medication-dosage')),
      '2 tablets',
    );
    await save(tester);

    expect(doctor.backend.calls('$_base/medications/m1').single.data, {
      'dosage': '2 tablets',
    });
    expect(find.text('2 tablets'), findsOneWidget);
  });

  testWidgets('stop: asks first, sends the reason, shows Stopped', (
    tester,
  ) async {
    final doctor = DoctorMedsBackend();
    await openMedications(tester, doctor);

    await tester.tap(find.byKey(const Key('stop-medication-m1')));
    await tester.pumpAndSettle();
    expect(find.text('Stop this medication?'), findsOneWidget);
    await tester.enterText(
      find.byKey(const Key('stop-reason')),
      'Side effects',
    );
    await tester.tap(find.byKey(const Key('confirm-stop-medication')));
    await tester.pumpAndSettle();

    expect(doctor.backend.calls('$_base/medications/m1/stop').single.data, {
      'reason': 'Side effects',
    });
    expect(find.text('Medication stopped'), findsOneWidget);
    expect(find.text('Reason: \u2068Side effects\u2069'), findsOneWidget);
    expect(find.byKey(const Key('stop-medication-m1')), findsNothing);
  });

  testWidgets('a refusal from the server is shown in the form', (tester) async {
    final doctor = DoctorMedsBackend();
    doctor.backend.on(
      'PATCH',
      '$_base/medications/m1',
      (_) => FakeResponse.error(403, 'not_prescriber'),
    );
    await openMedications(tester, doctor);

    await tester.tap(find.byKey(const Key('edit-medication-m1')));
    await tester.pumpAndSettle();
    await tester.enterText(
      find.byKey(const Key('medication-dosage')),
      '2 tablets',
    );
    await save(tester);

    expect(
      find.text(
        'Only the doctor who prescribed this medication can change it.',
      ),
      findsOneWidget,
    );
  });

  testWidgets('Arabic: right to left', (tester) async {
    await openMedications(tester, DoctorMedsBackend(), language: 'ar');

    expect(find.text('أدوية الأطباء'), findsOneWidget);
    expect(
      directionOf(tester, find.byKey(const Key('doctor-meds-section'))),
      TextDirection.rtl,
    );
  });

  for (final language in ['en', 'ar']) {
    testWidgets('large text (1.5x) has no overflow, $language', (tester) async {
      await openMedications(
        tester,
        DoctorMedsBackend(),
        language: language,
        textScale: 1.5,
      );
      await scrollTo(tester, find.byKey(const Key('source-r1')));

      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('tap targets are large enough and labelled', (tester) async {
    await openMedications(tester, DoctorMedsBackend());

    await expectAccessibleTapTargets(tester);
  });
}
