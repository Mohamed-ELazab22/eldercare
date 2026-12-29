import 'package:eldercare/core/auth/session.dart';

import 'care_fixtures.dart';
import 'fake_backend.dart';
import 'medications_fixtures.dart';
import 'records_fixtures.dart';

/// Friday 18 December 2026, 11:00 in Cairo (09:00 UTC).
final now = DateTime.utc(2026, 12, 18, 9);

Map<String, dynamic> instructionJson() => {
  'id': 'i1',
  'patient_id': 'u1',
  'doctor': {'user_id': 'd1', 'full_name': 'Dr. Mona Adel'},
  'recipient_role': 'patient',
  'referral_id': null,
  'origin': 'plain_text',
  'status': 'approved',
  'current': {
    'version_number': 1,
    'content': {
      'goals': 'Walk without pain',
      'patient_instructions': 'Walk 20 minutes every morning',
      'rehab_instructions': null,
      'precautions': 'توقف لو حسيت بدوخة',
    },
    'is_approved': true,
    'approved_at': '2026-12-17T10:00:00Z',
    'created_at': '2026-12-17T10:00:00Z',
  },
  'history': null,
  'created_at': '2026-12-17T10:00:00Z',
  'updated_at': '2026-12-17T10:00:00Z',
};

const chips = [
  {
    'key': 'leafy_greens',
    'kind': 'checked',
    'label_en': 'Green leafy vegetables',
    'label_ar': 'خضار ورقي أخضر',
    'examples_en': 'Molokhia, spinach, rocket, lettuce, vine leaves, parsley',
    'examples_ar': 'ملوخية، سبانخ، جرجير، خس، ورق عنب، بقدونس',
  },
  {
    'key': 'tea',
    'kind': 'diary',
    'label_en': 'Tea',
    'label_ar': 'شاي',
    'examples_en': '',
    'examples_ar': '',
  },
];

/// A backend with something on every main screen: doses due now and
/// overdue, the food check-in not answered yet, an instruction, a doctor in
/// the care team, a medication, a reminder. Synthetic data only.
FakeBackend richBackend({
  String language = 'en',
  UserRole role = UserRole.patient,
}) {
  final backend = FakeBackend();
  final doses = [
    occurrenceJson(at: now.subtract(const Duration(minutes: 10))),
    occurrenceJson(
      sourceId: 'm2',
      name: 'Metformin 500 mg extended release tablets',
      at: now.subtract(const Duration(hours: 3)),
    ),
    occurrenceJson(
      sourceType: 'personal_reminder',
      sourceId: 'r1',
      name: 'Vitamin D',
      at: now.add(const Duration(hours: 6)),
    ),
  ];
  backend
    ..on(
      'GET',
      '/profiles/me',
      (_) => role == UserRole.patient
          ? FakeResponse(200, {
              ...patientProfileJson(),
              'preferred_language': language,
            })
          : FakeResponse(200, {
              'user_id': 'u1',
              'email': '${role.apiName}@example.test',
              'role': role.apiName,
              'full_name': 'Ahmed Kamal',
              'specialty': 'geriatrics',
              'demo_institution': 'Demo Clinic',
              'is_demo_account': true,
              'profile_completed': true,
            }),
    )
    ..on(
      'GET',
      '/me/occurrences',
      (_) => FakeResponse(200, occurrenceListJson(doses)),
    )
    ..on('GET', '/food/chips', (_) => const FakeResponse(200, {'chips': chips}))
    ..on(
      'GET',
      '/me/food-checkin',
      (_) => const FakeResponse(200, {
        'date': '2026-12-18',
        'checkin': null,
        'alcohol_asked': true,
      }),
    )
    ..on(
      'GET',
      '/me/food-settings',
      (_) => const FakeResponse(200, {
        'alcohol_asked': true,
        'drinks_alcohol': false,
      }),
    )
    ..on(
      'GET',
      '/patients/u1/instructions',
      (_) => FakeResponse(200, {
        'items': [instructionJson()],
      }),
    )
    ..on(
      'GET',
      '/relationships',
      (_) => FakeResponse(200, {
        'items': [
          relationshipJson(
            counterpart: role == UserRole.patient
                ? doctorCounterpartJson()
                : patientCounterpartJson(),
          ),
        ],
      }),
    )
    ..on('GET', '/invitations', (_) => const FakeResponse(200, {'items': []}))
    ..on('GET', '/referrals', (_) => const FakeResponse(200, {'items': []}))
    ..on(
      'GET',
      '/patients/u1/referrals',
      (_) => const FakeResponse(200, {'items': []}),
    )
    ..on(
      'GET',
      '/physiotherapists',
      (_) => const FakeResponse(200, {'items': []}),
    )
    ..on(
      'GET',
      '/patients/u1/medications',
      (_) => FakeResponse(200, {
        'items': [medicationJson()],
      }),
    )
    ..on(
      'GET',
      '/patients/u1/personal-reminders',
      (_) => FakeResponse(200, {
        'items': [reminderJson()],
      }),
    )
    ..on(
      'GET',
      '/patients/u1/adherence',
      (_) => FakeResponse(200, adherenceJson()),
    );
  final patient = recorderJson(id: 'p1', role: 'patient', name: 'Sara Ali');
  final me = recorderJson(id: 'u1', role: 'doctor', name: 'Dr. Mona Adel');
  backend
    ..on(
      'GET',
      '/patients/p1/history',
      (_) => FakeResponse(200, items([historyJson(recorder: patient)])),
    )
    ..on(
      'GET',
      '/patients/p1/diagnoses',
      (_) => FakeResponse(200, items([diagnosisJson(recorder: me)])),
    )
    ..on(
      'GET',
      '/patients/p1/allergies',
      (_) => FakeResponse(200, items([allergyJson(recorder: me)])),
    )
    ..on(
      'GET',
      '/patients/p1/vitals',
      (_) => FakeResponse(200, {
        'items': [vitalJson(recorder: me)],
        'total': 1,
      }),
    )
    ..on(
      'GET',
      '/patients/p1/documents',
      (_) => FakeResponse(200, items([documentJson(recorder: me)])),
    );
  return backend;
}
