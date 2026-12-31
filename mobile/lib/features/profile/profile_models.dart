import '../../core/auth/session.dart';
import '../../l10n/app_localizations.dart';

/// The answer of GET /profiles/me: a patient or a provider profile.
sealed class Profile {
  const Profile({
    required this.userId,
    required this.email,
    required this.role,
    required this.fullName,
  });

  final String userId;
  final String email;
  final UserRole role;
  final String fullName;

  factory Profile.fromJson(Map<String, dynamic> json) =>
      UserRole.fromApi(json['role'] as String) == UserRole.patient
      ? PatientProfile.fromJson(json)
      : ProviderProfile.fromJson(json);
}

class EmergencyContact {
  const EmergencyContact({
    required this.name,
    required this.phone,
    this.relationship,
  });

  final String name;
  final String phone;
  final String? relationship;

  factory EmergencyContact.fromJson(Map<String, dynamic> json) =>
      EmergencyContact(
        name: json['name'] as String,
        phone: json['phone'] as String,
        relationship: json['relationship'] as String?,
      );

  Map<String, dynamic> toJson() => {
    'name': name,
    'phone': phone,
    'relationship': relationship,
  };
}

class PatientProfile extends Profile {
  const PatientProfile({
    required super.userId,
    required super.email,
    required super.fullName,
    required this.dateOfBirth,
    required this.gender,
    required this.preferredLanguage,
    required this.timezone,
    required this.emergencyContact,
  }) : super(role: UserRole.patient);

  final DateTime? dateOfBirth;

  /// 'male', 'female' or null (not given).
  final String? gender;

  /// 'ar' or 'en'.
  final String preferredLanguage;

  /// IANA name, for example Africa/Cairo.
  final String timezone;
  final EmergencyContact? emergencyContact;

  factory PatientProfile.fromJson(Map<String, dynamic> json) {
    final birth = json['date_of_birth'] as String?;
    final contact = json['emergency_contact'] as Map<String, dynamic>?;
    return PatientProfile(
      userId: json['user_id'] as String,
      email: json['email'] as String,
      fullName: json['full_name'] as String,
      dateOfBirth: birth == null ? null : DateTime.parse(birth),
      gender: json['gender'] as String?,
      preferredLanguage: json['preferred_language'] as String,
      timezone: json['timezone'] as String,
      emergencyContact: contact == null
          ? null
          : EmergencyContact.fromJson(contact),
    );
  }
}

class ProviderProfile extends Profile {
  const ProviderProfile({
    required super.userId,
    required super.email,
    required super.role,
    required super.fullName,
    required this.specialty,
    required this.demoInstitution,
    required this.isDemoAccount,
    required this.profileCompleted,
    this.pendingApproval = false,
  });

  /// A code such as 'geriatrics' (see [specialtiesFor]).
  final String? specialty;
  final String? demoInstitution;

  /// FR-007: always true in the MVP; the app shows a "Demo account" badge.
  final bool isDemoAccount;

  /// FR-006: false until name, specialty and institution are filled in.
  final bool profileCompleted;

  /// ADR-042: true until an operator approves the account. A pending account
  /// has no patient access; approval does not verify qualifications.
  final bool pendingApproval;

  factory ProviderProfile.fromJson(Map<String, dynamic> json) =>
      ProviderProfile(
        userId: json['user_id'] as String,
        email: json['email'] as String,
        role: UserRole.fromApi(json['role'] as String),
        fullName: json['full_name'] as String,
        specialty: json['specialty'] as String?,
        demoInstitution: json['demo_institution'] as String?,
        isDemoAccount: json['is_demo_account'] as bool,
        profileCompleted: json['profile_completed'] as bool,
        pendingApproval: json['verification_status'] == 'pending',
      );
}

/// Specialty codes per role; must match backend/app/modules/profiles/specialties.py.
const doctorSpecialties = [
  'general_practice',
  'internal_medicine',
  'geriatrics',
  'cardiology',
  'neurology',
  'orthopedics',
  'endocrinology',
  'rheumatology',
  'pulmonology',
  'nephrology',
  'other',
];

const physiotherapistSpecialties = [
  'orthopedic',
  'neurological',
  'geriatric',
  'cardiopulmonary',
  'sports',
  'other',
];

List<String> specialtiesFor(UserRole role) => switch (role) {
  UserRole.doctor => doctorSpecialties,
  UserRole.physiotherapist => physiotherapistSpecialties,
  UserRole.patient => const [],
};

/// The translated label of a specialty code. Unknown codes are shown as they are.
String specialtyLabel(AppLocalizations l10n, String code) => switch (code) {
  'general_practice' => l10n.specialtyGeneralPractice,
  'internal_medicine' => l10n.specialtyInternalMedicine,
  'geriatrics' => l10n.specialtyGeriatrics,
  'cardiology' => l10n.specialtyCardiology,
  'neurology' => l10n.specialtyNeurology,
  'orthopedics' => l10n.specialtyOrthopedics,
  'endocrinology' => l10n.specialtyEndocrinology,
  'rheumatology' => l10n.specialtyRheumatology,
  'pulmonology' => l10n.specialtyPulmonology,
  'nephrology' => l10n.specialtyNephrology,
  'orthopedic' => l10n.specialtyOrthopedic,
  'neurological' => l10n.specialtyNeurological,
  'geriatric' => l10n.specialtyGeriatric,
  'cardiopulmonary' => l10n.specialtyCardiopulmonary,
  'sports' => l10n.specialtySports,
  'other' => l10n.specialtyOther,
  _ => code,
};

/// Time zones offered in the patient form. The backend accepts any IANA name;
/// a saved zone that is not in this list is added to the choices.
const commonTimezones = [
  'Africa/Cairo',
  'Asia/Riyadh',
  'Asia/Dubai',
  'Asia/Kuwait',
  'Asia/Qatar',
  'Asia/Amman',
  'Asia/Beirut',
  'Asia/Baghdad',
  'Africa/Khartoum',
  'Africa/Tripoli',
  'Africa/Tunis',
  'Africa/Algiers',
  'Africa/Casablanca',
  'Europe/London',
  'Europe/Berlin',
  'America/New_York',
  'UTC',
];
