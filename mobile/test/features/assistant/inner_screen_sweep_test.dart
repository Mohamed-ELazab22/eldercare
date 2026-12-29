import 'dart:math';

import 'package:eldercare/app.dart';
import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/core/routing/app_router.dart';
import 'package:eldercare/core/time/clock.dart';
import 'package:eldercare/core/widgets/common.dart';
import 'package:eldercare/features/assistant/assistant_settings.dart';
import 'package:eldercare/features/instructions/instructions_models.dart';
import 'package:eldercare/features/instructions/instructions_screens.dart';
import 'package:eldercare/features/instructions/voice_recorder.dart';
import 'package:eldercare/features/instructions/voice_screens.dart';
import 'package:eldercare/features/medications/medication_widgets.dart';
import 'package:eldercare/features/medications/medications_models.dart';
import 'package:eldercare/features/medications/patient_medications_screen.dart';
import 'package:eldercare/features/medications/reminder_form_screen.dart';
import 'package:eldercare/features/medications/reminder_setup.dart';
import 'package:eldercare/features/progress/progress_repository.dart';
import 'package:eldercare/features/progress/progress_screen.dart';
import 'package:eldercare/features/records/document_files.dart';
import 'package:eldercare/features/records/documents_screen.dart';
import 'package:eldercare/features/records/entries_screens.dart';
import 'package:eldercare/features/records/record_widgets.dart';
import 'package:eldercare/features/records/records_models.dart';
import 'package:eldercare/features/records/vitals_screen.dart';
import 'package:eldercare/features/rehab/exercise_form_screen.dart';
import 'package:eldercare/features/rehab/referral_screen.dart';
import 'package:eldercare/features/rehab/rehab_models.dart';
import 'package:eldercare/features/rehab/rehab_screens.dart';
import 'package:eldercare/features/safety/ingredient_confirm_screen.dart';
import 'package:eldercare/features/safety/medicine_search_screen.dart';
import 'package:eldercare/features/safety/safety_check_screen.dart';
import 'package:eldercare/features/safety/safety_models.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/elderly_fixtures.dart';
import '../../support/fake_backend.dart';
import '../../support/medications_fixtures.dart';
import '../../support/records_fixtures.dart';
import '../../support/safety_fixtures.dart';
import '../instructions/voice_test.dart'
    show FakeRecorder, voiceInstructionJson, voiceJson;
import '../progress/progress_test.dart' show progressJson;
import '../rehab/rehab_screens_test.dart'
    show exerciseJson, occurrencesJson, planJson, referralJson;

/// The sweep of screens opened from inside the main ones: forms, detail
/// screens and the doctor's record sections. Each is pushed over Home the
/// way the app opens it, at 2x phone text, in English and Arabic, with
/// elderly mode off and on, and scrolled to its end so that every part of a
/// long list is built. Fails on any overflow or layout error, and on an
/// error state (which would mean the screen showed no real content).
///
/// The signed-in user is u1; the doctor's and physiotherapist's patient is
/// p1. Synthetic data only.
class Inner {
  const Inner(this.name, this.build);
  final String name;
  final Widget Function() build;
}

const _doctor = RecordsViewer(userId: 'u1', role: UserRole.doctor);
const _patient = RecordsViewer(userId: 'u1', role: UserRole.patient);
final _me = recorderJson(id: 'u1', role: 'doctor', name: 'Dr. Mona Adel');
final _sara = recorderJson(id: 'p1', role: 'patient', name: 'Sara Ali');

Referral _referral({String doctorId = 'd1', String physioId = 'f1'}) =>
    Referral.fromJson(
      referralJson(doctorId: doctorId, physioId: physioId, patientId: 'p1'),
    );

/// A Safety Check with one of every kind of line, so the longest panel is
/// checked.
final _check = checkJson(
  compared: [existingJson(), sharedReminderRefJson()],
  findings: [
    findingJson(),
    findingJson(severity: 'moderate'),
    findingJson(type: 'same_ingredient', severity: null),
    allergyFindingJson(),
  ],
  gaps: [
    notCoveredJson(),
    allergyGapJson(),
    {'reason': 'allergies_not_shared'},
  ],
  aiWarnings: [aiWarningJson()],
);

/// The doctor's food diary (M11) with a long "something else" entry, a day
/// not recorded and one known interaction, as the progress screen shows it.
final _foodLog = {
  'patient_id': 'p1',
  'timezone': 'Africa/Cairo',
  'start': '2026-12-12',
  'end': '2026-12-18',
  'alcohol': 'prefer_not',
  'alcohol_answered_at': '2026-12-10T10:00:00Z',
  'diary': [
    {
      'date': '2026-12-18',
      'status': 'answered',
      'none_of_these': false,
      'items': [
        {
          'key': 'leafy_greens',
          'label_en': 'Green leafy vegetables',
          'label_ar': 'خضار ورقي أخضر',
          'other_text': null,
        },
        {
          'key': 'other',
          'label_en': 'Something else',
          'label_ar': 'حاجة تانية',
          'other_text': 'Koshari with extra fried onions and tomato sauce',
        },
      ],
    },
    {'date': '2026-12-17', 'status': 'not_recorded'},
  ],
  'interactions': [
    {
      'food_key': 'leafy_greens',
      'food_label_en': 'Green leafy vegetables',
      'food_label_ar': 'خضار ورقي أخضر',
      'from_settings': false,
      'ddinter_food_item': 'food high in vitamin K',
      'medicine': {
        'kind': 'doctor_medication',
        'id': 'm1',
        'name': 'Synthetic Coag 5 mg film-coated tablets',
        'verification': null,
      },
      'ingredient': 'Betacoag',
      'severity': 'moderate',
      'source_severity_raw': 'Moderate',
      'mechanism': 'Antagonism',
      'management': 'Keep vitamin K intake steady.',
      'source': 'DDInter',
      'source_version': 'DDInter 2.0 pages, synthetic',
      'dates': ['2026-12-18'],
    },
  ],
  'medicines_without_food_data': [
    {
      'kind': 'personal_reminder',
      'id': 'r1',
      'name': 'Herbal mix',
      'verification': 'patient_reported_unverified',
    },
  ],
};

final screens = <UserRole, List<Inner>>{
  UserRole.patient: [
    Inner('new reminder', () => const ReminderFormScreen()),
    Inner(
      'edit reminder',
      () => ReminderFormScreen(
        reminder: PersonalReminder.fromJson(reminderJson()),
      ),
    ),
    Inner('reminder help', () => const ReminderHelpScreen()),
    Inner('exact alarms', () => const ExactAlarmScreen()),
    Inner(
      'history',
      () => const HistoryScreen(patientId: 'u1', viewer: _patient),
    ),
    Inner('history form', () => const HistoryForm(patientId: 'u1')),
    Inner(
      'diagnoses',
      () => const DiagnosesScreen(patientId: 'u1', viewer: _patient),
    ),
    Inner(
      'allergies',
      () => const AllergiesScreen(patientId: 'u1', viewer: _patient),
    ),
    Inner(
      'vitals',
      () => const VitalsScreen(patientId: 'u1', viewer: _patient),
    ),
    Inner(
      'vital form',
      () => const VitalForm(
        patientId: 'u1',
        initialType: VitalType.bloodPressure,
      ),
    ),
    Inner(
      'documents',
      () => const DocumentsScreen(patientId: 'u1', viewer: _patient),
    ),
    Inner(
      'upload document',
      () => const UploadDocumentScreen(
        patientId: 'u1',
        file: PickedDocument(
          path: 'synthetic/lab_results.pdf',
          name: 'Blood test results, December.pdf',
          sizeBytes: 245000,
        ),
      ),
    ),
    Inner('referral', () => const ReferralScreen(referralId: 'ref1')),
  ],
  UserRole.doctor: [
    Inner(
      'medications',
      () => const PatientMedicationsScreen(patientId: 'p1', doctorId: 'u1'),
    ),
    Inner('new medication', () => const DoctorMedicationForm(patientId: 'p1')),
    Inner(
      'edit medication',
      () => DoctorMedicationForm(
        patientId: 'p1',
        medication: DoctorMedication.fromJson(medicationJson()),
      ),
    ),
    Inner(
      'medicine search',
      () => const MedicineSearchScreen(
        initialQuery: 'cordarone',
        allowFreeText: true,
        offerAiSuggestions: true,
      ),
    ),
    Inner(
      'ingredient confirm',
      () => const IngredientConfirmScreen(name: 'Glucophage XR 750'),
    ),
    Inner(
      'safety check',
      () => SafetyCheckScreen(
        patientId: 'p1',
        medicine: const FreeTextChoice('Cordarone 200 mg'),
        onProceed: (_) async {},
      ),
    ),
    Inner(
      'instructions',
      () => const DoctorInstructionsScreen(
        patientId: 'p1',
        rehabilitationShared: true,
      ),
    ),
    Inner(
      'new instruction',
      () => const InstructionFormScreen(
        patientId: 'p1',
        rehabilitationShared: true,
      ),
    ),
    Inner(
      'edit instruction',
      () => InstructionFormScreen(
        patientId: 'p1',
        existing: Instruction.fromJson(instructionJson()),
        rehabilitationShared: true,
      ),
    ),
    Inner(
      'referral instruction',
      () => InstructionFormScreen(
        patientId: 'p1',
        rehabilitationShared: true,
        fixedReferral: _referral(doctorId: 'u1'),
      ),
    ),
    Inner(
      'voice record',
      () => const VoiceRecordScreen(
        patientId: 'p1',
        recipient: InstructionRecipient.patient,
      ),
    ),
    Inner('voice draft', () => const VoiceDraftScreen(instructionId: 'v1')),
    Inner(
      'history',
      () => const HistoryScreen(patientId: 'p1', viewer: _doctor),
    ),
    Inner(
      'edit history',
      () => HistoryForm(
        patientId: 'p1',
        entry: HistoryEntry.fromJson(historyJson(recorder: _sara)),
      ),
    ),
    Inner(
      'diagnoses',
      () => const DiagnosesScreen(patientId: 'p1', viewer: _doctor),
    ),
    Inner(
      'edit diagnosis',
      () => DiagnosisForm(
        patientId: 'p1',
        entry: Diagnosis.fromJson(diagnosisJson(recorder: _me)),
      ),
    ),
    Inner(
      'allergies',
      () => const AllergiesScreen(patientId: 'p1', viewer: _doctor),
    ),
    Inner(
      'edit allergy',
      () => AllergyForm(
        patientId: 'p1',
        entry: Allergy.fromJson(allergyJson(recorder: _me)),
      ),
    ),
    Inner('vitals', () => const VitalsScreen(patientId: 'p1', viewer: _doctor)),
    Inner(
      'edit vital',
      () => VitalForm(
        patientId: 'p1',
        initialType: VitalType.bloodPressure,
        entry: VitalSign.fromJson(vitalJson(recorder: _me)),
      ),
    ),
    Inner(
      'documents',
      () => const DocumentsScreen(patientId: 'p1', viewer: _doctor),
    ),
    Inner(
      'rehabilitation',
      () => const PatientRehabScreen(patientId: 'p1', documentsShared: true),
    ),
    Inner(
      'new referral',
      () => const NewReferralScreen(patientId: 'p1', documentsShared: true),
    ),
    Inner('referral', () => const ReferralScreen(referralId: 'ref1')),
    Inner(
      'progress',
      () => const PatientProgressScreen(
        source: PatientSource('p1'),
        patientName: 'Sara Ali',
      ),
    ),
  ],
  UserRole.physiotherapist: [
    Inner('referral', () => const ReferralScreen(referralId: 'ref1')),
    Inner('new exercise', () => const ExerciseFormScreen(referralId: 'ref1')),
    Inner(
      'edit exercise',
      () => ExerciseFormScreen(
        referralId: 'ref1',
        exercise: Exercise.fromJson(exerciseJson()),
      ),
    ),
    Inner(
      'progress',
      () => const PatientProgressScreen(
        source: ReferralSource('ref1'),
        patientName: 'Sara Ali',
      ),
    ),
  ],
};

/// [richBackend] plus the data of the inner screens.
FakeBackend innerBackend(String language, UserRole role) {
  final referral = switch (role) {
    UserRole.patient => referralJson(),
    UserRole.doctor => referralJson(doctorId: 'u1', patientId: 'p1'),
    UserRole.physiotherapist => referralJson(physioId: 'u1', patientId: 'p1'),
  };
  final mine = role == UserRole.patient ? 'u1' : 'p1';
  final backend = richBackend(language: language, role: role)
    ..on('GET', '/referrals/ref1', (_) => FakeResponse(200, referral))
    ..on('GET', '/referrals/ref1/plan', (_) => FakeResponse(200, planJson()))
    ..on(
      'GET',
      '/referrals/ref1/occurrences',
      (_) => FakeResponse(200, occurrencesJson(pain: 8)),
    )
    ..on(
      'GET',
      '/patients/$mine/referrals',
      (_) => FakeResponse(200, items([referral])),
    )
    ..on(
      'GET',
      '/referrals/ref1/progress',
      (_) => FakeResponse(200, progressJson()),
    )
    ..on(
      'GET',
      '/patients/p1/progress',
      (_) => FakeResponse(200, progressJson()),
    )
    ..on('GET', '/patients/p1/food-log', (_) => FakeResponse(200, _foodLog))
    ..on('POST', '/patients/p1/safety-checks', (_) => FakeResponse(201, _check))
    ..on('GET', '/catalog/search', (r) {
      return FakeResponse(200, {
        'query': r.queryParameters['q'],
        'items': [
          matchJson(productJson(), confident: true),
          matchJson(genericJson()),
        ],
      });
    })
    ..on(
      'POST',
      '/catalog/suggest',
      (_) => const FakeResponse(200, {
        'query': 'x',
        'available': true,
        'label': 'AI suggestion',
        'items': [],
      }),
    )
    ..on(
      'POST',
      '/catalog/ingredient-suggestions',
      (_) => const FakeResponse(200, {
        'query': 'x',
        'available': true,
        'label': 'AI suggestion',
        'items': [
          {'id': 'i1', 'name': 'Metformin'},
        ],
      }),
    )
    ..on(
      'GET',
      '/catalog/ingredients',
      (r) => FakeResponse(200, {
        'query': r.queryParameters['q'],
        'items': [
          {'id': 'i1', 'name': 'Metformin'},
        ],
      }),
    )
    ..on(
      'GET',
      '/patients/p1/instructions',
      (_) => FakeResponse(200, {
        'items': [instructionJson()],
      }),
    )
    ..on(
      'GET',
      '/instructions/v1',
      (_) => FakeResponse(200, voiceInstructionJson()),
    )
    ..on(
      'GET',
      '/instructions/v1/voice',
      (_) => FakeResponse(200, voiceJson('draft_ready')),
    );
  // Records, medications and reminders of the patient: u1 when the patient
  // looks at their own, p1 for the doctor.
  for (final id in ['u1', 'p1']) {
    backend
      ..on(
        'GET',
        '/patients/$id/history',
        (_) => FakeResponse(200, items([historyJson(recorder: _sara)])),
      )
      ..on(
        'GET',
        '/patients/$id/diagnoses',
        (_) => FakeResponse(200, items([diagnosisJson(recorder: _me)])),
      )
      ..on(
        'GET',
        '/patients/$id/allergies',
        (_) => FakeResponse(200, items([allergyJson(recorder: _me)])),
      )
      ..on(
        'GET',
        '/patients/$id/vitals',
        (_) => FakeResponse(200, {
          'items': [vitalJson(recorder: _me)],
          'total': 1,
        }),
      )
      ..on(
        'GET',
        '/patients/$id/documents',
        (_) => FakeResponse(200, items([documentJson(recorder: _me)])),
      )
      ..on(
        'GET',
        '/patients/$id/medications',
        (_) => FakeResponse(200, items([medicationJson()])),
      )
      ..on(
        'GET',
        '/patients/$id/personal-reminders',
        (_) => FakeResponse(200, items([reminderJson()])),
      )
      ..on(
        'GET',
        '/patients/$id/adherence',
        (_) => FakeResponse(200, adherenceJson()),
      );
  }
  return backend;
}

/// Scrolls every vertical list on the top screen to its end, step by step,
/// so that items far down a lazy list are built and laid out too.
Future<void> scrollThrough(WidgetTester tester, String reason) async {
  final vertical = find.byWidgetPredicate(
    (w) =>
        w is Scrollable &&
        axisDirectionToAxis(w.axisDirection) == Axis.vertical,
  );
  for (var i = 0; i < vertical.evaluate().length; i++) {
    final position = tester.state<ScrollableState>(vertical.at(i)).position;
    for (var step = 0; step < 100; step++) {
      if (position.pixels >= position.maxScrollExtent) break;
      position.jumpTo(
        min(
          position.pixels + position.viewportDimension * 0.8,
          position.maxScrollExtent,
        ),
      );
      await tester.pump();
      expect(tester.takeException(), isNull, reason: reason);
    }
  }
}

void main() {
  for (final MapEntry(key: role, value: inner) in screens.entries) {
    for (final language in ['en', 'ar']) {
      for (final elderly in [false, true]) {
        testWidgets('${role.apiName} inner screens, 2.0x, $language, '
            'elderly ${elderly ? 'on' : 'off'}', (tester) async {
          final backend = innerBackend(language, role);
          await pumpApp(
            tester,
            backend: backend,
            storage: MemoryTokenStorage(session('a', 'r', role: role)),
            assistantStore: MemoryAssistantSettingsStore(
              AssistantSettings(elderlyMode: elderly, largerTextAsked: true),
            ),
            languageStore: MemoryLanguageStore(language),
            textScale: 2.0,
            overrides: [
              clockProvider.overrideWithValue(() => now),
              voiceRecorderFactoryProvider.overrideWithValue(FakeRecorder.new),
            ],
          );
          final navigator = ProviderScope.containerOf(
            tester.element(find.byType(ElderCareApp)),
          ).read(routerProvider).routerDelegate.navigatorKey.currentState!;
          for (final screen in inner) {
            backend.unscripted.clear();
            navigator.push(
              MaterialPageRoute<void>(builder: (_) => screen.build()),
            );
            await tester.pumpAndSettle();
            expect(tester.takeException(), isNull, reason: screen.name);
            await scrollThrough(tester, screen.name);
            expect(backend.unscripted, isEmpty, reason: screen.name);
            expect(
              find.byType(ErrorView),
              findsNothing,
              reason: '${screen.name}: ${backend.unscripted}',
            );
            expect(
              find.byType(SectionError),
              findsNothing,
              reason: '${screen.name}: ${backend.unscripted}',
            );
            navigator.pop();
            await tester.pumpAndSettle();
          }
        });
      }
    }
  }
}
