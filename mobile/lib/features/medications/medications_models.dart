import '../records/records_models.dart' show formatApiDate, parseDate;
import '../safety/safety_models.dart' show CatalogItem;

/// Medications, personal reminders, occurrences and adherence (FR-027–FR-037).
///
/// Times from the server are UTC instants. Screens show them in the patient's
/// profile time zone (it wins over the phone's zone, M4 decision 4).

/// Where an occurrence or answer comes from. A personal reminder is never a
/// prescription, and the app always shows the two differently (BR-006).
enum SourceType {
  doctorMedication('doctor_medication'),
  personalReminder('personal_reminder');

  const SourceType(this.apiName);
  final String apiName;

  static SourceType fromApi(String value) =>
      values.firstWhere((t) => t.apiName == value);
}

/// Whether the medication or reminder behind an occurrence still runs.
enum SourceState {
  active,
  stopped,
  deleted;

  static SourceState fromApi(String value) => values.byName(value);
}

// --- schedule (SRS 6.5) -------------------------------------------------------

enum ScheduleKind {
  fixedTimes('fixed_times'),
  asNeeded('as_needed');

  const ScheduleKind(this.apiName);
  final String apiName;

  static ScheduleKind fromApi(String value) =>
      values.firstWhere((k) => k.apiName == value);
}

/// Same limits as the server (SRS 6.5); the server checks them again.
const maxScheduleTimes = 6;
const allWeekdays = [1, 2, 3, 4, 5, 6, 7]; // 1 = Monday ... 7 = Sunday

/// When a medication is taken. Times ("HH:MM") and dates are local to the
/// patient's time zone.
class Schedule {
  const Schedule({
    required this.kind,
    this.times = const [],
    this.daysOfWeek = allWeekdays,
    required this.startDate,
    this.endDate,
  });

  final ScheduleKind kind;
  final List<String> times;
  final List<int> daysOfWeek;
  final DateTime startDate;
  final DateTime? endDate;

  bool get everyDay => daysOfWeek.length == 7;

  factory Schedule.fromJson(Map<String, dynamic> json) => Schedule(
    kind: ScheduleKind.fromApi(json['kind'] as String),
    times: (json['times'] as List).cast<String>(),
    daysOfWeek: (json['days_of_week'] as List).cast<int>(),
    startDate: parseDate(json['start_date'])!,
    endDate: parseDate(json['end_date']),
  );

  Map<String, dynamic> toJson() => {
    'kind': kind.apiName,
    'times': kind == ScheduleKind.fixedTimes
        ? ([...times]..sort())
        : <String>[],
    'days_of_week': [...daysOfWeek]..sort(),
    'start_date': formatApiDate(startDate),
    'end_date': endDate == null ? null : formatApiDate(endDate!),
  };
}

// --- doctor medications (FR-027, FR-028) --------------------------------------

class Person {
  const Person({required this.userId, required this.fullName});
  final String userId;
  final String fullName;

  factory Person.fromJson(Map<String, dynamic> json) => Person(
    userId: json['user_id'] as String,
    fullName: json['full_name'] as String,
  );
}

/// Stopped by the doctor, or completed once the end date has passed
/// (derived by the server, never stored).
enum MedicationState {
  active,
  stopped,
  completed;

  static MedicationState fromApi(String value) => values.byName(value);
}

class DoctorMedication {
  const DoctorMedication({
    required this.id,
    required this.patientId,
    required this.prescriber,
    required this.enteredName,
    this.product,
    required this.dosage,
    this.instructions,
    required this.schedule,
    required this.state,
    this.stoppedAt,
    this.stoppedReason,
  });

  final String id;
  final String patientId;
  final Person prescriber;

  /// The product's name, or the name as typed for free text ("unmapped").
  final String enteredName;

  /// The confirmed catalog product; null for free text.
  final CatalogItem? product;
  final String dosage;
  final String? instructions;
  final Schedule schedule;
  final MedicationState state;
  final DateTime? stoppedAt;
  final String? stoppedReason;

  bool get isStopped => state == MedicationState.stopped;

  /// Only the prescribing doctor edits or stops it, and only while it is not
  /// stopped (BR-016). The backend checks this again.
  bool canChange(String userId) => prescriber.userId == userId && !isStopped;

  /// The prescribing doctor may link a free-text medication to a product,
  /// once (M5 decision 9).
  bool canLink(String userId) => canChange(userId) && product == null;

  factory DoctorMedication.fromJson(Map<String, dynamic> json) =>
      DoctorMedication(
        id: json['id'] as String,
        patientId: json['patient_id'] as String,
        prescriber: Person.fromJson(json['prescriber'] as Map<String, dynamic>),
        enteredName: json['entered_name'] as String,
        product: _product(json['catalog_product']),
        dosage: json['dosage'] as String,
        instructions: json['instructions'] as String?,
        schedule: Schedule.fromJson(json['schedule'] as Map<String, dynamic>),
        state: MedicationState.fromApi(json['state'] as String),
        stoppedAt: _instant(json['stopped_at']),
        stoppedReason: json['stopped_reason'] as String?,
      );
}

// --- personal reminders (FR-029, FR-030) --------------------------------------

/// The patient's own reminder. It is never a prescription and is always
/// labelled "patient-reported, unverified" when a doctor sees it.
class PersonalReminder {
  const PersonalReminder({
    required this.id,
    required this.medicationName,
    this.product,
    this.dosageNote,
    required this.schedule,
    required this.sharedWithDoctors,
  });

  final String id;
  final String medicationName;

  /// The optional catalog link the patient chose (M5 decision 10).
  final CatalogItem? product;
  final String? dosageNote;
  final Schedule schedule;
  final bool sharedWithDoctors;

  factory PersonalReminder.fromJson(Map<String, dynamic> json) =>
      PersonalReminder(
        id: json['id'] as String,
        medicationName: json['medication_name'] as String,
        product: _product(json['catalog_product']),
        dosageNote: json['dosage_note'] as String?,
        schedule: Schedule.fromJson(json['schedule'] as Map<String, dynamic>),
        sharedWithDoctors: json['shared_with_doctors'] as bool,
      );
}

// --- occurrences (FR-032, FR-035; SRS 6.5) ------------------------------------

/// Not Recorded only means that no answer was given in the app. It never
/// means missed or not taken (BR-010).
enum OccurrenceStatus {
  taken('taken'),
  skipped('skipped'),
  due('due'),
  notRecorded('not_recorded');

  const OccurrenceStatus(this.apiName);
  final String apiName;

  static OccurrenceStatus fromApi(String value) =>
      values.firstWhere((s) => s.apiName == value);
}

/// One planned dose of a medication or reminder.
class Occurrence {
  const Occurrence({
    required this.sourceType,
    required this.sourceId,
    required this.medicationName,
    this.medicationNameAr,
    this.dosage,
    required this.scheduledAt,
    required this.status,
    required this.opensAt,
    required this.closesAt,
    this.respondedAt,
    required this.sourceState,
  });

  final SourceType sourceType;
  final String sourceId;

  /// Shown inside the app only, never in notification text.
  final String medicationName;

  /// The linked catalog product's Arabic name, shown when the app is in
  /// Arabic; null for free text (see [MedicineName]).
  final String? medicationNameAr;
  final String? dosage;

  /// UTC.
  final DateTime scheduledAt;
  final OccurrenceStatus status;

  /// The answer window: 1 hour before until 24 hours after (SRS 6.5 rule 4).
  final DateTime opensAt;
  final DateTime closesAt;
  final DateTime? respondedAt;
  final SourceState sourceState;

  bool get isPrescribed => sourceType == SourceType.doctorMedication;

  /// One occurrence of one source: the same key on every phone and every
  /// reload (used for notification ids and pending answers).
  String get key =>
      '${sourceType.apiName}:$sourceId:${scheduledAt.toUtc().toIso8601String()}';

  /// Whether Taken or Skipped can be sent now. A deleted reminder's doses
  /// cannot be answered; a stopped medication's earlier doses can.
  bool canAnswerAt(DateTime now) =>
      status == OccurrenceStatus.due &&
      sourceState != SourceState.deleted &&
      !now.isBefore(opensAt) &&
      !now.isAfter(closesAt);

  /// Whether this dose can still be answered but its time passed more than
  /// [late] ago (Home shows it as overdue; SRS 6.5 rule 4a).
  bool isOverdueAt(DateTime now, {required Duration late}) =>
      canAnswerAt(now) && now.difference(scheduledAt) > late;

  factory Occurrence.fromJson(Map<String, dynamic> json) {
    final window = json['answer_window'] as Map<String, dynamic>;
    return Occurrence(
      sourceType: SourceType.fromApi(json['source_type'] as String),
      sourceId: json['source_id'] as String,
      medicationName: json['medication_name'] as String,
      medicationNameAr: json['medication_name_ar'] as String?,
      dosage: json['dosage'] as String?,
      scheduledAt: _instant(json['scheduled_at'])!,
      status: OccurrenceStatus.fromApi(json['status'] as String),
      opensAt: _instant(window['opens_at'])!,
      closesAt: _instant(window['closes_at'])!,
      respondedAt: _instant(json['responded_at']),
      sourceState: SourceState.fromApi(json['source_state'] as String),
    );
  }
}

class OccurrenceList {
  const OccurrenceList({
    required this.items,
    required this.timezone,
    required this.serverTime,
  });

  final List<Occurrence> items;

  /// The patient's profile time zone, for example "Africa/Cairo".
  final String timezone;
  final DateTime serverTime;

  factory OccurrenceList.fromJson(Map<String, dynamic> json) => OccurrenceList(
    items: [
      for (final item in json['items'] as List)
        Occurrence.fromJson(item as Map<String, dynamic>),
    ],
    timezone: json['timezone'] as String,
    serverTime: _instant(json['server_time'])!,
  );
}

// --- adherence (FR-034, FR-036, FR-037; BR-017) -------------------------------

enum AnswerResponse { taken, skipped }

/// A saved answer. It is final: it cannot be changed or undone (BR-017).
class Answer {
  const Answer({
    required this.sourceType,
    required this.sourceId,
    required this.scheduledAt,
    required this.response,
    required this.respondedAt,
  });

  final SourceType sourceType;
  final String sourceId;
  final DateTime scheduledAt;
  final AnswerResponse response;
  final DateTime respondedAt;

  factory Answer.fromJson(Map<String, dynamic> json) => Answer(
    sourceType: SourceType.fromApi(json['source_type'] as String),
    sourceId: json['source_id'] as String,
    scheduledAt: _instant(json['scheduled_at'])!,
    response: AnswerResponse.values.byName(json['response'] as String),
    respondedAt: _instant(json['responded_at'])!,
  );
}

/// Kept separate, never merged into one score (BR-010). Due doses can still
/// be answered and are not part of the summary yet.
class AdherenceCounts {
  const AdherenceCounts({
    required this.taken,
    required this.skipped,
    required this.notRecorded,
    required this.due,
  });

  final int taken;
  final int skipped;
  final int notRecorded;
  final int due;

  factory AdherenceCounts.fromJson(Map<String, dynamic> json) =>
      AdherenceCounts(
        taken: json['taken'] as int,
        skipped: json['skipped'] as int,
        notRecorded: json['not_recorded'] as int,
        due: json['due'] as int,
      );
}

class SourceSummary {
  const SourceSummary({
    required this.sourceType,
    required this.sourceId,
    required this.medicationName,
    required this.sourceState,
    required this.counts,
  });

  final SourceType sourceType;
  final String sourceId;
  final String medicationName;
  final SourceState sourceState;
  final AdherenceCounts counts;

  bool get isPrescribed => sourceType == SourceType.doctorMedication;

  factory SourceSummary.fromJson(Map<String, dynamic> json) => SourceSummary(
    sourceType: SourceType.fromApi(json['source_type'] as String),
    sourceId: json['source_id'] as String,
    medicationName: json['medication_name'] as String,
    sourceState: SourceState.fromApi(json['source_state'] as String),
    counts: AdherenceCounts.fromJson(json),
  );
}

class AdherenceSummary {
  const AdherenceSummary({
    required this.days,
    required this.timezone,
    required this.totals,
    required this.bySource,
    required this.items,
  });

  final int days;
  final String timezone;
  final AdherenceCounts totals;
  final List<SourceSummary> bySource;

  /// Every occurrence in the period, newest first.
  final List<Occurrence> items;

  factory AdherenceSummary.fromJson(Map<String, dynamic> json) =>
      AdherenceSummary(
        days: json['days'] as int,
        timezone: json['timezone'] as String,
        totals: AdherenceCounts.fromJson(
          json['totals'] as Map<String, dynamic>,
        ),
        bySource: [
          for (final item in json['by_source'] as List)
            SourceSummary.fromJson(item as Map<String, dynamic>),
        ],
        items: [
          for (final item in json['items'] as List)
            Occurrence.fromJson(item as Map<String, dynamic>),
        ],
      );
}

/// A UTC instant from the server, or null.
DateTime? _instant(Object? value) =>
    value == null ? null : DateTime.parse(value as String).toUtc();

CatalogItem? _product(Object? json) =>
    json == null ? null : CatalogItem.fromJson(json as Map<String, dynamic>);
