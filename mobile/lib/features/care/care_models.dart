import '../../l10n/app_localizations.dart';

/// The four consent scopes (SRS FR-014), in their fixed order.
/// A doctor sees a kind of data only while the patient has granted its scope.
enum Scope {
  medicalRecords('medical_records'),
  medications('medications'),
  documents('documents'),
  rehabilitation('rehabilitation');

  const Scope(this.apiName);
  final String apiName;

  static Scope fromApi(String value) =>
      values.firstWhere((s) => s.apiName == value);

  /// Server lists may be null (no scopes attached) or in any order.
  static List<Scope> listFromApi(Object? json) {
    if (json == null) return const [];
    final names = (json as List).cast<String>().toSet();
    return [
      for (final s in values)
        if (names.contains(s.apiName)) s,
    ];
  }

  static List<String> toApi(Iterable<Scope> scopes) => [
    for (final s in values)
      if (scopes.contains(s)) s.apiName,
  ];
}

String scopeLabel(AppLocalizations l10n, Scope scope) => switch (scope) {
  Scope.medicalRecords => l10n.scopeMedicalRecords,
  Scope.medications => l10n.scopeMedications,
  Scope.documents => l10n.scopeDocuments,
  Scope.rehabilitation => l10n.scopeRehabilitation,
};

/// One sentence saying what the scope shares, shown under each toggle.
String scopeDescription(AppLocalizations l10n, Scope scope) => switch (scope) {
  Scope.medicalRecords => l10n.scopeMedicalRecordsInfo,
  Scope.medications => l10n.scopeMedicationsInfo,
  Scope.documents => l10n.scopeDocumentsInfo,
  Scope.rehabilitation => l10n.scopeRehabilitationInfo,
};

enum InvitationStatus { pending, accepted, rejected, expired, cancelled }

/// An invitation the signed-in user created.
class Invitation {
  const Invitation({
    required this.id,
    required this.code,
    required this.status,
    required this.proposedScopes,
    required this.expiresAt,
  });

  final String id;

  /// Shown as XXXX-XXXX.
  final String code;
  final InvitationStatus status;
  final List<Scope> proposedScopes;
  final DateTime expiresAt;

  bool get isOpen => status == InvitationStatus.pending;

  factory Invitation.fromJson(Map<String, dynamic> json) => Invitation(
    id: json['id'] as String,
    code: json['code'] as String,
    status: InvitationStatus.values.byName(json['status'] as String),
    proposedScopes: Scope.listFromApi(json['proposed_scopes']),
    expiresAt: DateTime.parse(json['expires_at'] as String).toLocal(),
  );
}

/// Who sent a code, as the person entering it may see before accepting
/// (FR-012): a doctor's name, specialty and demo badge; a patient's name only.
class InvitationPreview {
  const InvitationPreview({
    required this.inviterRole,
    required this.inviterName,
    required this.specialty,
    required this.isDemoAccount,
    required this.proposedScopes,
    required this.expiresAt,
  });

  /// 'patient' or 'doctor'.
  final String inviterRole;
  final String inviterName;
  final String? specialty;
  final bool isDemoAccount;
  final List<Scope> proposedScopes;
  final DateTime expiresAt;

  bool get fromDoctor => inviterRole == 'doctor';

  factory InvitationPreview.fromJson(Map<String, dynamic> json) {
    final inviter = json['inviter'] as Map<String, dynamic>;
    return InvitationPreview(
      inviterRole: inviter['role'] as String,
      inviterName: inviter['full_name'] as String,
      specialty: inviter['specialty'] as String?,
      isDemoAccount: inviter['is_demo_account'] as bool? ?? false,
      proposedScopes: Scope.listFromApi(json['proposed_scopes']),
      expiresAt: DateTime.parse(json['expires_at'] as String).toLocal(),
    );
  }
}

/// The other side of a care relationship.
class Counterpart {
  const Counterpart({
    required this.userId,
    required this.role,
    required this.fullName,
    this.specialty,
    this.isDemoAccount = false,
    this.age,
    this.gender,
  });

  final String userId;
  final String role;
  final String fullName;

  /// Doctors only.
  final String? specialty;
  final bool isDemoAccount;

  /// Patients only (a related doctor sees age and gender, SRS 6.3).
  final int? age;
  final String? gender;

  factory Counterpart.fromJson(Map<String, dynamic> json) => Counterpart(
    userId: json['user_id'] as String,
    role: json['role'] as String,
    fullName: json['full_name'] as String,
    specialty: json['specialty'] as String?,
    isDemoAccount: json['is_demo_account'] as bool? ?? false,
    age: json['age'] as int?,
    gender: json['gender'] as String?,
  );
}

class CareRelationship {
  const CareRelationship({
    required this.id,
    required this.active,
    required this.scopes,
    required this.counterpart,
  });

  final String id;
  final bool active;

  /// Active consents; always empty for an ended relationship.
  final List<Scope> scopes;
  final Counterpart counterpart;

  factory CareRelationship.fromJson(Map<String, dynamic> json) =>
      CareRelationship(
        id: json['id'] as String,
        active: json['status'] == 'active',
        scopes: Scope.listFromApi(json['scopes']),
        counterpart: Counterpart.fromJson(
          json['counterpart'] as Map<String, dynamic>,
        ),
      );
}

/// Letters and digits used in codes: no 0/O and no 1/I, so they cannot be
/// confused when read aloud or typed (same list as the backend).
const codeAlphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';

/// Turns what a person types ("abcd efgh", "ABCDEFGH") into "ABCD-EFGH", or
/// returns null when it cannot be a valid code. The server checks it again.
String? normalizeCode(String input) {
  final code = input.replaceAll(RegExp(r'[\s-]'), '').toUpperCase();
  if (code.length != 8 || !code.split('').every(codeAlphabet.contains)) {
    return null;
  }
  return '${code.substring(0, 4)}-${code.substring(4)}';
}
