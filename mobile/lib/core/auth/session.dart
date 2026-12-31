/// The three roles (SRS 2). There is no admin and no family member role.
enum UserRole {
  patient('patient'),
  doctor('doctor'),
  physiotherapist('physiotherapist');

  const UserRole(this.apiName);

  /// The value the backend uses.
  final String apiName;

  bool get isProvider => this != patient;

  static UserRole fromApi(String value) =>
      values.firstWhere((r) => r.apiName == value);
}

/// The signed-in user, as returned by the backend with every token response.
class AppUser {
  const AppUser({
    required this.id,
    required this.email,
    required this.role,
    this.consentNeeded = false,
  });

  final String id;
  final String email;
  final UserRole role;

  /// M16 (ADR-041): the account has not agreed to the current health-data
  /// consent text yet (made before M16). The app asks once, after sign-in.
  final bool consentNeeded;

  factory AppUser.fromJson(Map<String, dynamic> json) => AppUser(
    id: json['id'] as String,
    email: json['email'] as String,
    role: UserRole.fromApi(json['role'] as String),
    consentNeeded: json['consent_needed'] as bool? ?? false,
  );

  Map<String, dynamic> toJson() => {
    'id': id,
    'email': email,
    'role': role.apiName,
    'consent_needed': consentNeeded,
  };
}

/// What we keep while a user is signed in.
///
/// - [accessToken]: short-lived (15 minutes), sent with every request.
/// - [refreshToken]: exchanged for a new pair when the access token expires.
///   The server rotates it: each one can be used only once.
class Session {
  const Session({
    required this.accessToken,
    required this.refreshToken,
    required this.user,
  });

  final String accessToken;
  final String refreshToken;
  final AppUser user;

  /// Reads the backend's token response (login, register, refresh, password change).
  factory Session.fromJson(Map<String, dynamic> json) => Session(
    accessToken: json['access_token'] as String,
    refreshToken: json['refresh_token'] as String,
    user: AppUser.fromJson(json['user'] as Map<String, dynamic>),
  );
}
