/// JSON bodies as the backend returns them for invitations and relationships.
library;

Map<String, dynamic> invitationJson({
  String id = 'i1',
  String code = 'ABCD-EFGH',
  String status = 'pending',
  List<String>? scopes = const ['medical_records', 'medications'],
}) => {
  'id': id,
  'code': code,
  'status': status,
  'proposed_scopes': scopes,
  'expires_at': '2026-12-15T10:00:00Z',
  'created_at': '2026-12-13T10:00:00Z',
};

Map<String, dynamic> previewJson({
  bool fromDoctor = true,
  List<String>? scopes,
}) => {
  'inviter': fromDoctor
      ? {
          'role': 'doctor',
          'full_name': 'Dr. Mona Adel',
          'specialty': 'geriatrics',
          'is_demo_account': true,
        }
      : {
          'role': 'patient',
          'full_name': 'Sara Ali',
          'specialty': null,
          'is_demo_account': null,
        },
  'proposed_scopes': scopes,
  'expires_at': '2026-12-15T10:00:00Z',
};

Map<String, dynamic> doctorCounterpartJson({
  String id = 'd1',
  String name = 'Dr. Mona Adel',
}) => {
  'user_id': id,
  'role': 'doctor',
  'full_name': name,
  'specialty': 'geriatrics',
  'is_demo_account': true,
  'age': null,
  'gender': null,
};

Map<String, dynamic> patientCounterpartJson({
  String id = 'p1',
  String name = 'Sara Ali',
}) => {
  'user_id': id,
  'role': 'patient',
  'full_name': name,
  'specialty': null,
  'is_demo_account': null,
  'age': 76,
  'gender': 'female',
};

Map<String, dynamic> relationshipJson({
  String id = 'r1',
  String status = 'active',
  List<String> scopes = const ['medical_records'],
  Map<String, dynamic>? counterpart,
}) => {
  'id': id,
  'status': status,
  'created_at': '2026-12-13T10:00:00Z',
  'terminated_at': status == 'active' ? null : '2026-12-14T10:00:00Z',
  'scopes': status == 'active' ? scopes : <String>[],
  'counterpart': counterpart ?? doctorCounterpartJson(),
};
