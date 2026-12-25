/// Synthetic medication JSON, as the backend returns it.
library;

Map<String, dynamic> scheduleJson({
  String kind = 'fixed_times',
  List<String> times = const ['08:00', '20:00'],
  List<int> days = const [1, 2, 3, 4, 5, 6, 7],
  String startDate = '2026-12-01',
  String? endDate,
}) => {
  'kind': kind,
  'times': kind == 'as_needed' ? <String>[] : times,
  'days_of_week': days,
  'start_date': startDate,
  'end_date': endDate,
};

Map<String, dynamic> _stamps() => {
  'created_at': '2026-12-01T08:00:00Z',
  'updated_at': '2026-12-01T08:00:00Z',
};

Map<String, dynamic> medicationJson({
  String id = 'm1',
  String prescriberId = 'doc1',
  String prescriberName = 'Dr. Omar Hassan',
  String name = 'Amlodipine 5 mg',
  String dosage = '1 tablet',
  String? instructions = 'After breakfast',
  Map<String, dynamic>? schedule,
  String state = 'active',
  String? stoppedAt,
  String? stoppedReason,
  Map<String, dynamic>? product,
}) => {
  'record_type': 'doctor_medication',
  'id': id,
  'patient_id': 'p1',
  'prescriber': {'user_id': prescriberId, 'full_name': prescriberName},
  'entered_name': name,
  'mapping_status': product == null ? 'unmapped' : 'mapped',
  'catalog_product': product,
  'safety_check_id': null,
  'dosage': dosage,
  'instructions': instructions,
  'schedule': schedule ?? scheduleJson(),
  'status': state == 'stopped' ? 'stopped' : 'active',
  'state': state,
  'stopped_at': stoppedAt,
  'stopped_reason': stoppedReason,
  'version': 1,
  ..._stamps(),
};

Map<String, dynamic> reminderJson({
  String id = 'r1',
  String name = 'Vitamin D',
  String? dosageNote = '1 capsule',
  Map<String, dynamic>? schedule,
  bool shared = false,
  Map<String, dynamic>? product,
}) => {
  'record_type': 'personal_reminder',
  'verification': 'patient_reported_unverified',
  'id': id,
  'patient_id': 'p1',
  'medication_name': name,
  'catalog_product': product,
  'dosage_note': dosageNote,
  'schedule': schedule ?? scheduleJson(times: ['14:00']),
  'shared_with_doctors': shared,
  'version': 1,
  ..._stamps(),
};

/// [at] is the UTC dose time; the answer window is 1 hour before until 24
/// hours after it.
Map<String, dynamic> occurrenceJson({
  String sourceType = 'doctor_medication',
  String sourceId = 'm1',
  String name = 'Amlodipine 5 mg',
  String? nameAr,
  String? dosage = '1 tablet',
  required DateTime at,
  String status = 'due',
  String? respondedAt,
  String sourceState = 'active',
}) => {
  'source_type': sourceType,
  'source_id': sourceId,
  'medication_name': name,
  'medication_name_ar': nameAr,
  'dosage': dosage,
  'scheduled_at': at.toUtc().toIso8601String(),
  'schedule_version': 1,
  'status': status,
  'answer_window': {
    'opens_at': at.toUtc().subtract(const Duration(hours: 1)).toIso8601String(),
    'closes_at': at.toUtc().add(const Duration(hours: 24)).toIso8601String(),
  },
  'responded_at': respondedAt,
  'source_state': sourceState,
  'verification': sourceType == 'doctor_medication'
      ? 'prescribed'
      : 'patient_reported_unverified',
};

Map<String, dynamic> occurrenceListJson(
  List<Map<String, dynamic>> items, {
  String timezone = 'Africa/Cairo',
  DateTime? serverTime,
}) => {
  'items': items,
  'timezone': timezone,
  'server_time': (serverTime ?? DateTime.utc(2026, 12, 18, 9))
      .toIso8601String(),
};

Map<String, dynamic> answerJson({
  String sourceType = 'doctor_medication',
  String sourceId = 'm1',
  required DateTime at,
  String response = 'taken',
  String operationId = 'op1',
}) => {
  'id': 'a1',
  'source_type': sourceType,
  'source_id': sourceId,
  'scheduled_at': at.toUtc().toIso8601String(),
  'response': response,
  'responded_at': at.toUtc().add(const Duration(minutes: 5)).toIso8601String(),
  'client_operation_id': operationId,
  'schedule_version': 1,
};

Map<String, dynamic> countsJson({
  int taken = 0,
  int skipped = 0,
  int notRecorded = 0,
  int due = 0,
}) => {
  'taken': taken,
  'skipped': skipped,
  'not_recorded': notRecorded,
  'due': due,
};

Map<String, dynamic> adherenceJson({
  int days = 7,
  Map<String, dynamic>? totals,
  List<Map<String, dynamic>> bySource = const [],
  List<Map<String, dynamic>> items = const [],
}) => {
  'days': days,
  'period_start': '2026-12-11T22:00:00Z',
  'period_end': '2026-12-18T09:00:00Z',
  'timezone': 'Africa/Cairo',
  'totals': totals ?? countsJson(),
  'by_source': bySource,
  'items': items,
};

Map<String, dynamic> sourceSummaryJson({
  String sourceType = 'doctor_medication',
  String sourceId = 'm1',
  String name = 'Amlodipine 5 mg',
  String sourceState = 'active',
  int taken = 0,
  int skipped = 0,
  int notRecorded = 0,
  int due = 0,
}) => {
  'source_type': sourceType,
  'source_id': sourceId,
  'medication_name': name,
  'source_state': sourceState,
  'verification': sourceType == 'doctor_medication'
      ? 'prescribed'
      : 'patient_reported_unverified',
  ...countsJson(
    taken: taken,
    skipped: skipped,
    notRecorded: notRecorded,
    due: due,
  ),
};

/// The signed-in test patient's profile (time zone Africa/Cairo).
Map<String, dynamic> patientProfileJson({String timezone = 'Africa/Cairo'}) => {
  'user_id': 'u1',
  'email': 'patient@example.test',
  'role': 'patient',
  'full_name': 'Sara Ali',
  'date_of_birth': '1950-03-01',
  'gender': 'female',
  'preferred_language': 'en',
  'timezone': timezone,
  'emergency_contact': null,
};
