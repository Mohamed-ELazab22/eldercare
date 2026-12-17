import '../../core/auth/session.dart';

/// Who recorded an entry. The app shows patient-entered and doctor-entered
/// content differently (BR-011).
class Recorder {
  const Recorder({
    required this.userId,
    required this.role,
    required this.fullName,
  });

  final String userId;
  final UserRole role;
  final String fullName;

  factory Recorder.fromJson(Map<String, dynamic> json) => Recorder(
    userId: json['user_id'] as String,
    role: UserRole.fromApi(json['role'] as String),
    fullName: json['full_name'] as String,
  );
}

/// Shared by every record: who recorded it and when.
abstract class RecordEntry {
  const RecordEntry({required this.id, required this.recorder});
  final String id;
  final Recorder recorder;

  /// Only the person who recorded an entry may change it (BR-013).
  bool recordedBy(String userId) => recorder.userId == userId;
}

/// A date without a time, sent and received as "YYYY-MM-DD".
DateTime? parseDate(Object? value) =>
    value == null ? null : DateTime.parse(value as String);

String formatApiDate(DateTime date) =>
    '${date.year.toString().padLeft(4, '0')}-'
    '${date.month.toString().padLeft(2, '0')}-'
    '${date.day.toString().padLeft(2, '0')}';

// --- medical history ---------------------------------------------------------

enum HistoryCategory {
  chronicCondition('chronic_condition'),
  previousCondition('previous_condition'),
  surgery('surgery');

  const HistoryCategory(this.apiName);
  final String apiName;

  static HistoryCategory fromApi(String value) =>
      values.firstWhere((c) => c.apiName == value);
}

class HistoryEntry extends RecordEntry {
  const HistoryEntry({
    required super.id,
    required super.recorder,
    required this.category,
    required this.description,
    this.onsetDate,
  });

  final HistoryCategory category;
  final String description;
  final DateTime? onsetDate;

  factory HistoryEntry.fromJson(Map<String, dynamic> json) => HistoryEntry(
    id: json['id'] as String,
    recorder: Recorder.fromJson(json['recorder'] as Map<String, dynamic>),
    category: HistoryCategory.fromApi(json['category'] as String),
    description: json['description'] as String,
    onsetDate: parseDate(json['onset_date']),
  );
}

// --- diagnoses ---------------------------------------------------------------

class Diagnosis extends RecordEntry {
  const Diagnosis({
    required super.id,
    required super.recorder,
    required this.title,
    required this.diagnosedOn,
    this.notes,
  });

  final String title;
  final DateTime diagnosedOn;
  final String? notes;

  factory Diagnosis.fromJson(Map<String, dynamic> json) => Diagnosis(
    id: json['id'] as String,
    recorder: Recorder.fromJson(json['recorder'] as Map<String, dynamic>),
    title: json['title'] as String,
    diagnosedOn: parseDate(json['diagnosed_on'])!,
    notes: json['notes'] as String?,
  );
}

// --- allergies ---------------------------------------------------------------

enum AllergySeverity { mild, moderate, severe }

class Allergy extends RecordEntry {
  const Allergy({
    required super.id,
    required super.recorder,
    required this.allergen,
    required this.reaction,
    required this.severity,
  });

  final String allergen;
  final String reaction;
  final AllergySeverity severity;

  factory Allergy.fromJson(Map<String, dynamic> json) => Allergy(
    id: json['id'] as String,
    recorder: Recorder.fromJson(json['recorder'] as Map<String, dynamic>),
    allergen: json['allergen'] as String,
    reaction: json['reaction'] as String,
    severity: AllergySeverity.values.byName(json['severity'] as String),
  );
}

// --- vital signs -------------------------------------------------------------

/// The five vital-sign types and their data-entry limits (SRS 6.7). These
/// limits only catch typing mistakes; they are not clinical limits, and the
/// app never says whether a value is normal. The server checks them again.
enum VitalType {
  bloodPressure('blood_pressure', min: 60, max: 260, decimals: false),
  heartRate('heart_rate', min: 20, max: 250, decimals: false),
  temperature('temperature', min: 30, max: 43, decimals: true),
  oxygenSaturation('oxygen_saturation', min: 50, max: 100, decimals: false),
  weight('weight', min: 20, max: 300, decimals: true);

  const VitalType(
    this.apiName, {
    required this.min,
    required this.max,
    required this.decimals,
  });

  final String apiName;

  /// For blood pressure these are the systolic limits; see [diastolicMin].
  final num min;
  final num max;

  /// Whether one decimal place is allowed (temperature, weight).
  final bool decimals;

  static const diastolicMin = 30;
  static const diastolicMax = 160;

  static VitalType fromApi(String value) =>
      values.firstWhere((t) => t.apiName == value);
}

class VitalSign extends RecordEntry {
  const VitalSign({
    required super.id,
    required super.recorder,
    required this.type,
    required this.value,
    required this.measuredAt,
  });

  final VitalType type;

  /// {'systolic': 130, 'diastolic': 85} for blood pressure, {'value': 72}
  /// for the other types.
  final Map<String, num> value;

  /// Local time.
  final DateTime measuredAt;

  num? get systolic => value['systolic'];
  num? get diastolic => value['diastolic'];
  num? get single => value['value'];

  factory VitalSign.fromJson(Map<String, dynamic> json) => VitalSign(
    id: json['id'] as String,
    recorder: Recorder.fromJson(json['recorder'] as Map<String, dynamic>),
    type: VitalType.fromApi(json['vital_type'] as String),
    value: (json['value'] as Map).cast<String, num>(),
    measuredAt: DateTime.parse(json['measured_at'] as String).toLocal(),
  );
}

class VitalPage {
  const VitalPage(this.items, this.total);
  final List<VitalSign> items;
  final int total;
}

// --- documents ---------------------------------------------------------------

/// The server's limits (FR-024). The app checks the size before uploading:
/// the server refuses a larger file at once, and the phone would only see a
/// broken connection instead of the server's answer.
const maxDocumentBytes = 10 * 1024 * 1024;
const allowedDocumentExtensions = ['pdf', 'jpg', 'jpeg', 'png'];

class MedicalDocument extends RecordEntry {
  const MedicalDocument({
    required super.id,
    required super.recorder,
    required this.title,
    required this.mimeType,
    required this.sizeBytes,
    required this.createdAt,
  });

  final String title;
  final String mimeType;
  final int sizeBytes;
  final DateTime createdAt;

  String get extension => switch (mimeType) {
    'application/pdf' => 'pdf',
    'image/png' => 'png',
    _ => 'jpg',
  };

  bool get isImage => mimeType.startsWith('image/');

  factory MedicalDocument.fromJson(Map<String, dynamic> json) =>
      MedicalDocument(
        id: json['id'] as String,
        recorder: Recorder.fromJson(json['recorder'] as Map<String, dynamic>),
        title: json['title'] as String,
        mimeType: json['mime_type'] as String,
        sizeBytes: json['size_bytes'] as int,
        createdAt: DateTime.parse(json['created_at'] as String).toLocal(),
      );
}
