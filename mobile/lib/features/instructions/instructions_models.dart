/// Doctor instructions (FR-057–FR-064). The backend decides who sees what: a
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
    this.draft,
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

  /// The AI draft waiting for approval: only for the author doctor (FR-063).
  final InstructionVersion? draft;

  /// Every version, newest first: only for the author doctor.
  final List<InstructionVersion>? history;
  final DateTime updatedAt;

  bool get isDelivered => status == 'approved';
  bool get isVoiceDraft => origin == 'voice_ai' && status == 'draft';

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
    draft: json['draft'] == null
        ? null
        : InstructionVersion.fromJson(json['draft'] as Map<String, dynamic>),
    history: (json['history'] as List?)
        ?.map((v) => InstructionVersion.fromJson(v as Map<String, dynamic>))
        .toList(),
    updatedAt: DateTime.parse(json['updated_at'] as String),
  );
}

/// Processing state of a voice instruction (FR-060), author only.
enum VoiceStatus {
  uploaded,
  transcribing,
  structuring,
  draftReady,
  failed;

  static VoiceStatus fromApi(String value) => switch (value) {
    'draft_ready' => draftReady,
    _ => values.byName(value),
  };

  bool get inProgress =>
      this == uploaded || this == transcribing || this == structuring;
}

class VoiceState {
  const VoiceState({
    required this.instructionId,
    required this.status,
    this.errorStage,
    this.errorCode,
    required this.durationSeconds,
    this.transcript,
    this.rawTranscript,
    required this.transcriptEdited,
    this.missingTerms = const [],
    required this.audioAvailable,
  });

  final String instructionId;
  final VoiceStatus status;

  /// transcription or structuring, when failed.
  final String? errorStage;
  final String? errorCode;
  final int durationSeconds;

  /// The doctor's corrected text if any, else what was heard.
  final String? transcript;
  final String? rawTranscript;
  final bool transcriptEdited;

  /// Numbers and dose times said in the transcript but not found in the
  /// current draft. A warning for the doctor only: approving is still allowed.
  final List<String> missingTerms;
  final bool audioAvailable;

  factory VoiceState.fromJson(Map<String, dynamic> json) => VoiceState(
    instructionId: json['instruction_id'] as String,
    status: VoiceStatus.fromApi(json['status'] as String),
    errorStage: json['error_stage'] as String?,
    errorCode: json['error_code'] as String?,
    durationSeconds: json['duration_seconds'] as int,
    transcript: json['transcript'] as String?,
    rawTranscript: json['raw_transcript'] as String?,
    transcriptEdited: json['transcript_edited'] as bool,
    missingTerms: [
      for (final t in json['missing_terms'] as List? ?? const []) t as String,
    ],
    audioAvailable: json['audio_available'] as bool,
  );
}
