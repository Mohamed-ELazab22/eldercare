import '../medications/medications_models.dart' show Schedule;

/// How much of a referral the user may see (decided by the backend, M6
/// point C). The app shows what arrives; it never widens it.
enum ReferralView {
  full,
  preview,
  planAndReports,
  reportsOnly;

  static ReferralView fromApi(String value) => switch (value) {
    'full' => full,
    'preview' => preview,
    'plan_and_reports' => planAndReports,
    _ => reportsOnly,
  };
}

enum ReferralStatus {
  awaitingPatientConsent('awaiting_patient_consent'),
  pending('pending'),
  accepted('accepted'),
  rejected('rejected'),
  cancelled('cancelled'),
  completed('completed');

  const ReferralStatus(this.apiName);
  final String apiName;

  static ReferralStatus fromApi(String value) =>
      values.firstWhere((s) => s.apiName == value);

  bool get isOpen =>
      this == awaitingPatientConsent || this == pending || this == accepted;
}

class Person {
  const Person({required this.userId, required this.fullName, this.age});
  final String userId;
  final String fullName;
  final int? age;

  factory Person.fromJson(Map<String, dynamic> json) => Person(
    userId: json['user_id'] as String,
    fullName: json['full_name'] as String,
    age: json['age'] as int?,
  );
}

class SharedDocument {
  const SharedDocument({
    required this.documentId,
    required this.title,
    required this.mimeType,
    required this.status,
  });
  final String documentId;
  final String title;
  final String mimeType;

  /// proposed, active or revoked.
  final String status;

  factory SharedDocument.fromJson(Map<String, dynamic> json) => SharedDocument(
    documentId: json['document_id'] as String,
    title: json['title'] as String,
    mimeType: json['mime_type'] as String,
    status: json['status'] as String,
  );
}

/// One referral, at the view the backend allowed. Fields the view does not
/// carry are null (a preview has no patient, doctor or documents).
class Referral {
  const Referral({
    required this.id,
    required this.view,
    required this.status,
    this.reason,
    this.goals,
    this.precautions,
    this.rejectionReason,
    this.cancelReason,
    this.patient,
    this.doctor,
    this.physiotherapist,
    this.documents,
    this.hasPlan = false,
    this.createdAt,
  });

  final String id;
  final ReferralView view;
  final ReferralStatus status;
  final String? reason;
  final String? goals;
  final String? precautions;
  final String? rejectionReason;
  final String? cancelReason;
  final Person? patient;
  final Person? doctor;
  final Person? physiotherapist;
  final List<SharedDocument>? documents;
  final bool hasPlan;
  final DateTime? createdAt;

  factory Referral.fromJson(Map<String, dynamic> json) {
    Person? person(String key) => json[key] == null
        ? null
        : Person.fromJson(json[key] as Map<String, dynamic>);
    return Referral(
      id: json['id'] as String,
      view: ReferralView.fromApi(json['view'] as String),
      status: ReferralStatus.fromApi(json['status'] as String),
      reason: json['reason'] as String?,
      goals: json['goals'] as String?,
      precautions: json['precautions'] as String?,
      rejectionReason: json['rejection_reason'] as String?,
      cancelReason: json['cancel_reason'] as String?,
      patient: person('patient'),
      doctor: person('doctor'),
      physiotherapist: person('physiotherapist'),
      documents: (json['documents'] as List?)
          ?.map((d) => SharedDocument.fromJson(d as Map<String, dynamic>))
          .toList(),
      hasPlan: json['has_plan'] as bool? ?? false,
      createdAt: DateTime.tryParse(json['created_at'] as String? ?? ''),
    );
  }
}

class Exercise {
  const Exercise({
    required this.id,
    required this.name,
    required this.sets,
    required this.repetitions,
    this.holdSeconds,
    this.notes,
    required this.schedule,
    required this.isActive,
    required this.version,
  });

  final String id;
  final String name;
  final int sets;
  final int repetitions;
  final int? holdSeconds;
  final String? notes;
  final Schedule schedule;
  final bool isActive;
  final int version;

  factory Exercise.fromJson(Map<String, dynamic> json) => Exercise(
    id: json['id'] as String,
    name: json['name'] as String,
    sets: json['sets'] as int,
    repetitions: json['repetitions'] as int,
    holdSeconds: json['hold_seconds'] as int?,
    notes: json['notes'] as String?,
    schedule: Schedule.fromJson(json['schedule'] as Map<String, dynamic>),
    isActive: json['is_active'] as bool,
    version: json['version'] as int,
  );
}

class Plan {
  const Plan({
    required this.id,
    required this.title,
    this.goals,
    required this.status,
    required this.exercises,
  });

  final String id;
  final String title;
  final String? goals;

  /// active, completed or cancelled.
  final String status;
  final List<Exercise> exercises;

  bool get isActive => status == 'active';

  factory Plan.fromJson(Map<String, dynamic> json) => Plan(
    id: json['id'] as String,
    title: json['title'] as String,
    goals: json['goals'] as String?,
    status: json['status'] as String,
    exercises: [
      for (final e in json['exercises'] as List)
        Exercise.fromJson(e as Map<String, dynamic>),
    ],
  );
}

enum Difficulty {
  easy,
  ok,
  hard;

  static Difficulty? fromApi(String? value) =>
      value == null ? null : values.byName(value);
}

/// One exercise occurrence. Not Recorded is decided by the backend and never
/// means "missed" (BR-010).
class ExerciseOccurrence {
  const ExerciseOccurrence({
    required this.exerciseId,
    required this.scheduledAt,
    required this.name,
    required this.sets,
    required this.repetitions,
    this.holdSeconds,
    this.notes,
    required this.status,
    required this.opensAt,
    required this.closesAt,
    this.painLevel,
    this.difficulty,
    this.highPain = false,
  });

  final String exerciseId;
  final DateTime scheduledAt;
  final String name;
  final int sets;
  final int repetitions;
  final int? holdSeconds;
  final String? notes;

  /// completed, skipped, due or not_recorded.
  final String status;
  final DateTime opensAt;
  final DateTime closesAt;
  final int? painLevel;
  final Difficulty? difficulty;
  final bool highPain;

  bool canAnswerAt(DateTime now) =>
      status == 'due' && !now.isBefore(opensAt) && !now.isAfter(closesAt);

  factory ExerciseOccurrence.fromJson(Map<String, dynamic> json) =>
      ExerciseOccurrence(
        exerciseId: json['exercise_id'] as String,
        scheduledAt: DateTime.parse(json['scheduled_at'] as String),
        name: json['name'] as String,
        sets: json['sets'] as int,
        repetitions: json['repetitions'] as int,
        holdSeconds: json['hold_seconds'] as int?,
        notes: json['notes'] as String?,
        status: json['status'] as String,
        opensAt: DateTime.parse(json['opens_at'] as String),
        closesAt: DateTime.parse(json['closes_at'] as String),
        painLevel: json['pain_level'] as int?,
        difficulty: Difficulty.fromApi(json['difficulty'] as String?),
        highPain: json['high_pain'] as bool? ?? false,
      );
}

class OccurrencePage {
  const OccurrencePage({required this.counts, required this.items});
  final Map<String, int> counts;
  final List<ExerciseOccurrence> items;

  factory OccurrencePage.fromJson(Map<String, dynamic> json) => OccurrencePage(
    counts: (json['counts'] as Map<String, dynamic>).cast<String, int>(),
    items: [
      for (final i in json['items'] as List)
        ExerciseOccurrence.fromJson(i as Map<String, dynamic>),
    ],
  );
}

/// One coming exercise time of the patient, across all accepted referrals
/// (`GET /me/exercise-occurrences`, M12). Used only to plan exercise
/// reminders; the name never goes into a notification.
class UpcomingExercise {
  const UpcomingExercise({
    required this.exerciseId,
    required this.referralId,
    required this.scheduledAt,
    required this.name,
    required this.status,
  });

  final String exerciseId;
  final String referralId;
  final DateTime scheduledAt;
  final String name;

  /// completed, skipped, due or not_recorded.
  final String status;

  /// The same key on every phone and every reload (notification ids). The
  /// `exercise:` prefix keeps it apart from every dose key.
  String get key =>
      'exercise:$exerciseId:${scheduledAt.toUtc().toIso8601String()}';

  factory UpcomingExercise.fromJson(Map<String, dynamic> json) =>
      UpcomingExercise(
        exerciseId: json['exercise_id'] as String,
        referralId: json['referral_id'] as String,
        scheduledAt: DateTime.parse(json['scheduled_at'] as String),
        name: json['name'] as String,
        status: json['status'] as String,
      );
}

/// The prefix of an exercise's occurrence key (see [UpcomingExercise.key]).
const exerciseKeyPrefix = 'exercise:';

bool isExerciseKey(String? key) => key?.startsWith(exerciseKeyPrefix) ?? false;

class ReportComment {
  const ReportComment({required this.doctorName, required this.body});
  final String doctorName;
  final String body;

  factory ReportComment.fromJson(Map<String, dynamic> json) => ReportComment(
    doctorName: (json['doctor'] as Map<String, dynamic>)['full_name'] as String,
    body: json['body'] as String,
  );
}

class Report {
  const Report({
    required this.id,
    required this.reportType,
    required this.summary,
    this.observations,
    required this.versionCount,
    required this.comments,
    required this.createdAt,
  });

  final String id;

  /// progress_note or final_report.
  final String reportType;
  final String summary;
  final String? observations;
  final int versionCount;
  final List<ReportComment> comments;
  final DateTime createdAt;

  factory Report.fromJson(Map<String, dynamic> json) {
    final latest = json['latest'] as Map<String, dynamic>;
    return Report(
      id: json['id'] as String,
      reportType: json['report_type'] as String,
      summary: latest['summary'] as String,
      observations: latest['observations'] as String?,
      versionCount: json['version_count'] as int,
      comments: [
        for (final c in json['comments'] as List)
          ReportComment.fromJson(c as Map<String, dynamic>),
      ],
      createdAt: DateTime.parse(json['created_at'] as String),
    );
  }
}
