/// Synthetic medical-record JSON, as the backend returns it.
library;

Map<String, dynamic> recorderJson({
  String id = 'u1',
  String role = 'patient',
  String name = 'Sara Ali',
}) => {'user_id': id, 'role': role, 'full_name': name};

Map<String, dynamic> _stamps() => {
  'created_at': '2026-12-01T08:00:00Z',
  'updated_at': '2026-12-01T08:00:00Z',
};

Map<String, dynamic> historyJson({
  String id = 'h1',
  String category = 'chronic_condition',
  String description = 'Type 2 diabetes',
  String? onsetDate = '2015-03-01',
  Map<String, dynamic>? recorder,
}) => {
  'id': id,
  'patient_id': 'p1',
  'category': category,
  'description': description,
  'onset_date': onsetDate,
  'recorder': recorder ?? recorderJson(),
  ..._stamps(),
};

Map<String, dynamic> diagnosisJson({
  String id = 'd1',
  String title = 'Hypertension',
  String diagnosedOn = '2026-11-20',
  String? notes = 'Follow up in 3 months',
  Map<String, dynamic>? recorder,
}) => {
  'id': id,
  'patient_id': 'p1',
  'title': title,
  'diagnosed_on': diagnosedOn,
  'notes': notes,
  'recorder':
      recorder ?? recorderJson(id: 'doc1', role: 'doctor', name: 'Dr. Omar'),
  ..._stamps(),
};

Map<String, dynamic> allergyJson({
  String id = 'a1',
  String allergen = 'Penicillin',
  String reaction = 'Rash',
  String severity = 'moderate',
  Map<String, dynamic>? recorder,
}) => {
  'id': id,
  'patient_id': 'p1',
  'allergen': allergen,
  'reaction': reaction,
  'severity': severity,
  'recorder':
      recorder ?? recorderJson(id: 'doc1', role: 'doctor', name: 'Dr. Omar'),
  ..._stamps(),
};

Map<String, dynamic> vitalJson({
  String id = 'v1',
  String type = 'blood_pressure',
  Map<String, num> value = const {'systolic': 130, 'diastolic': 85},
  String measuredAt = '2026-12-10T07:30:00Z',
  Map<String, dynamic>? recorder,
}) => {
  'id': id,
  'patient_id': 'p1',
  'vital_type': type,
  'value': value,
  'measured_at': measuredAt,
  'recorder': recorder ?? recorderJson(),
  ..._stamps(),
};

Map<String, dynamic> documentJson({
  String id = 'doc-1',
  String title = 'Blood test',
  String mimeType = 'application/pdf',
  int sizeBytes = 643,
  Map<String, dynamic>? recorder,
}) => {
  'id': id,
  'patient_id': 'p1',
  'title': title,
  'mime_type': mimeType,
  'size_bytes': sizeBytes,
  'recorder': recorder ?? recorderJson(),
  'created_at': '2026-12-05T09:00:00Z',
};

Map<String, dynamic> items(List<Map<String, dynamic>> list) => {'items': list};
