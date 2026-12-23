// Home dashboards (FR-067, FR-068; ADR-031).

class LowAdherencePatient {
  const LowAdherencePatient({
    required this.patientId,
    required this.fullName,
    required this.taken,
    required this.skipped,
    required this.notRecorded,
    required this.takenPercent,
  });

  factory LowAdherencePatient.fromJson(Map<String, dynamic> json) =>
      LowAdherencePatient(
        patientId: json['patient_id'] as String,
        fullName: json['full_name'] as String,
        taken: json['taken'] as int,
        skipped: json['skipped'] as int,
        notRecorded: json['not_recorded'] as int,
        takenPercent: json['taken_percent'] as int,
      );

  final String patientId;
  final String fullName;
  final int taken;
  final int skipped;
  final int notRecorded;

  /// Of answered doses (Not Recorded is not counted, BR-010).
  final int takenPercent;
}

class UnansweredPatient {
  const UnansweredPatient({
    required this.patientId,
    required this.fullName,
    required this.unanswered,
    required this.earliestAt,
  });

  factory UnansweredPatient.fromJson(Map<String, dynamic> json) =>
      UnansweredPatient(
        patientId: json['patient_id'] as String,
        fullName: json['full_name'] as String,
        unanswered: json['unanswered'] as int,
        earliestAt: DateTime.parse(json['earliest_at'] as String).toLocal(),
      );

  final String patientId;
  final String fullName;
  final int unanswered;
  final DateTime earliestAt;
}

class DoctorDashboard {
  const DoctorDashboard({
    required this.lowAdherence,
    required this.unansweredToday,
    required this.patients,
    required this.notSharing,
  });

  factory DoctorDashboard.fromJson(Map<String, dynamic> json) =>
      DoctorDashboard(
        lowAdherence: [
          for (final item in json['low_adherence'] as List)
            LowAdherencePatient.fromJson(item as Map<String, dynamic>),
        ],
        unansweredToday: [
          for (final item in json['unanswered_today'] as List)
            UnansweredPatient.fromJson(item as Map<String, dynamic>),
        ],
        patients: json['patients'] as int,
        notSharing: json['patients_not_sharing_medications'] as int,
      );

  final List<LowAdherencePatient> lowAdherence;
  final List<UnansweredPatient> unansweredToday;
  final int patients;
  final int notSharing;
}

class HighPainAnswer {
  const HighPainAnswer({
    required this.referralId,
    required this.patientName,
    required this.exerciseName,
    required this.painLevel,
    required this.scheduledAt,
  });

  factory HighPainAnswer.fromJson(Map<String, dynamic> json) => HighPainAnswer(
    referralId: json['referral_id'] as String,
    patientName: json['patient_name'] as String,
    exerciseName: json['exercise_name'] as String,
    painLevel: json['pain_level'] as int,
    scheduledAt: DateTime.parse(json['scheduled_at'] as String).toLocal(),
  );

  final String referralId;
  final String patientName;
  final String exerciseName;
  final int painLevel;
  final DateTime scheduledAt;
}

class QuietPlan {
  const QuietPlan({
    required this.referralId,
    required this.patientName,
    required this.planTitle,
    required this.lastAnswerAt,
  });

  factory QuietPlan.fromJson(Map<String, dynamic> json) => QuietPlan(
    referralId: json['referral_id'] as String,
    patientName: json['patient_name'] as String,
    planTitle: json['plan_title'] as String,
    lastAnswerAt: switch (json['last_answer_at']) {
      final String at => DateTime.parse(at).toLocal(),
      _ => null,
    },
  );

  final String referralId;
  final String patientName;
  final String planTitle;
  final DateTime? lastAnswerAt;
}

class PhysiotherapistDashboard {
  const PhysiotherapistDashboard({
    required this.highPain,
    required this.noAnswers,
    required this.acceptedReferrals,
  });

  factory PhysiotherapistDashboard.fromJson(Map<String, dynamic> json) =>
      PhysiotherapistDashboard(
        highPain: [
          for (final item in json['high_pain'] as List)
            HighPainAnswer.fromJson(item as Map<String, dynamic>),
        ],
        noAnswers: [
          for (final item in json['no_answers'] as List)
            QuietPlan.fromJson(item as Map<String, dynamic>),
        ],
        acceptedReferrals: json['accepted_referrals'] as int,
      );

  final List<HighPainAnswer> highPain;
  final List<QuietPlan> noAnswers;
  final int acceptedReferrals;
}
