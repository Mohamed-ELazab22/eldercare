// Patient progress (FR-026; ADR-031 as amended on 2026-12-23).

DateTime _local(Object? value) => DateTime.parse(value! as String).toLocal();

class WeekAdherence {
  const WeekAdherence({
    required this.weekStart,
    required this.weekEnd,
    required this.taken,
    required this.skipped,
    required this.notRecorded,
    required this.takenPercent,
  });

  factory WeekAdherence.fromJson(Map<String, dynamic> json) => WeekAdherence(
    weekStart: DateTime.parse(json['week_start'] as String),
    weekEnd: DateTime.parse(json['week_end'] as String),
    taken: json['taken'] as int,
    skipped: json['skipped'] as int,
    notRecorded: json['not_recorded'] as int,
    takenPercent: json['taken_percent'] as int?,
  );

  /// Calendar dates in the patient's time zone.
  final DateTime weekStart;
  final DateTime weekEnd;
  final int taken;
  final int skipped;
  final int notRecorded;

  /// Of answered doses; null when nothing was answered that week.
  final int? takenPercent;
}

/// Daily mind exercises in one week (M13, ADR-039): engagement data for the
/// doctor, not a test.
class WeekMind {
  const WeekMind({
    required this.weekStart,
    required this.weekEnd,
    required this.daysPlayed,
    required this.correctPercent,
  });

  factory WeekMind.fromJson(Map<String, dynamic> json) => WeekMind(
    weekStart: DateTime.parse(json['week_start'] as String),
    weekEnd: DateTime.parse(json['week_end'] as String),
    daysPlayed: json['days_played'] as int,
    correctPercent: json['correct_percent'] as int?,
  );

  final DateTime weekStart;
  final DateTime weekEnd;

  /// Local days with at least one game (0-7).
  final int daysPlayed;

  /// Null when fewer than 3 days were played, so one day never looks like a
  /// decline.
  final int? correctPercent;
}

class PainPoint {
  const PainPoint({
    required this.scheduledAt,
    required this.painLevel,
    required this.exerciseName,
  });

  factory PainPoint.fromJson(Map<String, dynamic> json) => PainPoint(
    scheduledAt: _local(json['scheduled_at']),
    painLevel: json['pain_level'] as int,
    exerciseName: json['exercise_name'] as String,
  );

  final DateTime scheduledAt;
  final int painLevel;
  final String exerciseName;
}

class ProgressEvent {
  const ProgressEvent({
    required this.at,
    required this.kind,
    required this.label,
    required this.actorName,
  });

  factory ProgressEvent.fromJson(Map<String, dynamic> json) => ProgressEvent(
    at: _local(json['at']),
    kind: json['kind'] as String,
    label: json['label'] as String?,
    actorName: json['actor_name'] as String?,
  );

  final DateTime at;

  /// medication_added / _changed / _stopped, referral_sent / _accepted /
  /// _completed / _cancelled / _rejected, report_added.
  final String kind;

  /// Medication name, physiotherapist name or report type.
  final String? label;
  final String? actorName;
}

class PatientProgress {
  const PatientProgress({
    required this.medicationsShared,
    required this.rehabilitationShared,
    required this.adherence,
    required this.pain,
    required this.events,
    this.medicalRecordsShared = false,
    this.mind,
  });

  factory PatientProgress.fromJson(Map<String, dynamic> json) {
    final shared = json['shared'] as Map<String, dynamic>;
    return PatientProgress(
      medicationsShared: shared['medications'] as bool,
      rehabilitationShared: shared['rehabilitation'] as bool,
      medicalRecordsShared: shared['medical_records'] as bool? ?? false,
      mind: switch (json['mind']) {
        final List<dynamic> weeks => [
          for (final w in weeks) WeekMind.fromJson(w as Map<String, dynamic>),
        ],
        _ => null,
      },
      adherence: switch (json['adherence']) {
        final List<dynamic> weeks => [
          for (final w in weeks)
            WeekAdherence.fromJson(w as Map<String, dynamic>),
        ],
        _ => null,
      },
      pain: switch (json['pain']) {
        final List<dynamic> points => [
          for (final p in points) PainPoint.fromJson(p as Map<String, dynamic>),
        ],
        _ => null,
      },
      events: [
        for (final e in json['events'] as List)
          ProgressEvent.fromJson(e as Map<String, dynamic>),
      ],
    );
  }

  final bool medicationsShared;
  final bool rehabilitationShared;
  final bool medicalRecordsShared;

  /// Doctors with `medical_records` only; null otherwise.
  final List<WeekMind>? mind;

  /// Null when not shared with the viewer.
  final List<WeekAdherence>? adherence;
  final List<PainPoint>? pain;

  /// Newest first.
  final List<ProgressEvent> events;
}
