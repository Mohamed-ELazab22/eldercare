/// Doctor instructions (FR-057–FR-063). The backend decides who sees what: a
/// recipient gets only the delivered (approved) version; the author doctor
/// also gets the history.
library;

enum InstructionRecipient {
  patient,
  physiotherapist;

  static InstructionRecipient fromApi(String value) => values.byName(value);
}

/// The four fields of an instruction (FR-059). Any may be empty, not all.
class InstructionContent {
  const InstructionContent({
    this.goals,
    this.patientInstructions,
    this.rehabInstructions,
    this.precautions,
  });

  final String? goals;
  final String? patientInstructions;
  final String? rehabInstructions;
  final String? precautions;

  bool get isEmpty => [
    goals,
    patientInstructions,
    rehabInstructions,
    precautions,
  ].every((v) => v == null || v.trim().isEmpty);

  factory InstructionContent.fromJson(Map<String, dynamic> json) =>
      InstructionContent(
        goals: json['goals'] as String?,
        patientInstructions: json['patient_instructions'] as String?,
        rehabInstructions: json['rehab_instructions'] as String?,
        precautions: json['precautions'] as String?,
      );

  Map<String, dynamic> toJson() {
    String? clean(String? v) => v == null || v.trim().isEmpty ? null : v.trim();
    return {
      'goals': clean(goals),
      'patient_instructions': clean(patientInstructions),
      'rehab_instructions': clean(rehabInstructions),
      'precautions': clean(precautions),
    };
  }
}

class InstructionVersion {
  const InstructionVersion({
    required this.number,
    required this.content,
    required this.isApproved,
    required this.createdAt,
  });

  final int number;
  final InstructionContent content;
  final bool isApproved;
  final DateTime createdAt;

  factory InstructionVersion.fromJson(Map<String, dynamic> json) =>
      InstructionVersion(
        number: json['version_number'] as int,
        content: InstructionContent.fromJson(
          json['content'] as Map<String, dynamic>,
        ),
        isApproved: json['is_approved'] as bool,
        createdAt: DateTime.parse(json['created_at'] as String),
      );
}

class Instruction {
  const Instruction({
    required this.id,
    required this.patientId,
    required this.doctorName,
    required this.recipient,
    this.referralId,
    required this.origin,
    required this.status,
    this.current,
    this.history,
    required this.updatedAt,
  });

  final String id;
  final String patientId;
  final String doctorName;
  final InstructionRecipient recipient;
  final String? referralId;

  /// plain_text or voice_ai.
  final String origin;

  /// draft, approved or rejected. Recipients only ever get approved ones.
  final String status;

  /// The delivered version (null while a voice draft is not approved).
  final InstructionVersion? current;

  /// Every version, newest first: only for the author doctor.
  final List<InstructionVersion>? history;
  final DateTime updatedAt;

  bool get isDelivered => status == 'approved';

  factory Instruction.fromJson(Map<String, dynamic> json) => Instruction(
    id: json['id'] as String,
    patientId: json['patient_id'] as String,
    doctorName: (json['doctor'] as Map<String, dynamic>)['full_name'] as String,
    recipient: InstructionRecipient.fromApi(json['recipient_role'] as String),
    referralId: json['referral_id'] as String?,
    origin: json['origin'] as String,
    status: json['status'] as String,
    current: json['current'] == null
        ? null
        : InstructionVersion.fromJson(json['current'] as Map<String, dynamic>),
    history: (json['history'] as List?)
        ?.map((v) => InstructionVersion.fromJson(v as Map<String, dynamic>))
        .toList(),
    updatedAt: DateTime.parse(json['updated_at'] as String),
  );
}
