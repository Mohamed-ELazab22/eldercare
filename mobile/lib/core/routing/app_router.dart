import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../features/about/about_screen.dart';
import '../../features/auth/auth_controller.dart';
import '../../features/auth/consent_screen.dart';
import '../../features/auth/role_choice_screen.dart';
import '../../features/auth/login_screen.dart';
import '../../features/auth/register_screen.dart';
import '../../features/care/care_list_screen.dart';
import '../../features/care/enter_code_screen.dart';
import '../../features/care/invite_screen.dart';
import '../../features/care/requests_screen.dart';
import '../../features/directory/directory_screen.dart';
import '../../features/food/food_checkin_screens.dart';
import '../../features/mind/mind_screen.dart';
import '../../features/health/health_screen.dart';
import '../../features/home/home_screen.dart';
import '../../features/instructions/instructions_screens.dart';
import '../../features/medications/adherence_view.dart';
import '../../features/medications/my_medications_screen.dart';
import '../../features/notifications/notifications_screen.dart';
import '../../features/assistant/assistant_settings_screen.dart';
import '../../features/profile/account_screens.dart';
import '../../features/profile/edit_profile_screen.dart';
import '../../features/profile/profile_screen.dart';
import '../../features/records/patient_screen.dart';
import '../../features/records/records_screen.dart';
import '../../features/rehab/rehab_screens.dart';
import '../auth/session.dart';

/// Screens anyone can open without logging in. Signed out, the app starts on
/// the role choice (M16).
const _publicPaths = {'/welcome', '/login', '/register', '/status'};

/// The home path of a role: /patient, /doctor or /physiotherapist.
String homePath(UserRole role) => '/${role.apiName}';

/// Decides where the user may go. Returns a new path, or null to stay.
///
/// This only chooses screens. It is not a security check: the backend refuses
/// every request the user's role may not make.
String? redirectFor(AuthState auth, String path) {
  switch (auth) {
    case AuthRestoring():
      return path == '/splash' ? null : '/splash';
    case SignedOut():
      return _publicPaths.contains(path) ? null : '/welcome';
    case SignedIn(:final user):
      // M16 (ADR-041): an account made before the consent text agrees once
      // before anything else opens (the server status stays reachable).
      if (user.consentNeeded) {
        return path == '/consent' || path == '/status' ? null : '/consent';
      }
      final home = homePath(user.role);
      if (const {
        '/splash',
        '/welcome',
        '/login',
        '/register',
        '/consent',
        '/',
      }.contains(path)) {
        return home;
      }
      // Another role's screens (for example a patient opening /doctor/...).
      final firstSegment = '/${Uri.parse(path).pathSegments.firstOrNull ?? ''}';
      final otherHomes = UserRole.values
          .where((r) => r != user.role)
          .map(homePath);
      if (otherHomes.contains(firstSegment)) return home;
      return null;
  }
}

final routerProvider = Provider<GoRouter>((ref) {
  // GoRouter re-runs `redirect` whenever this notifier changes.
  final auth = ValueNotifier<AuthState>(ref.read(authControllerProvider));
  ref.listen(authControllerProvider, (_, next) => auth.value = next);

  final router = GoRouter(
    initialLocation: '/splash',
    refreshListenable: auth,
    redirect: (context, state) =>
        redirectFor(auth.value, state.matchedLocation),
    routes: [
      GoRoute(path: '/splash', builder: (_, _) => const SplashScreen()),
      GoRoute(path: '/welcome', builder: (_, _) => const RoleChoiceScreen()),
      GoRoute(
        path: '/login',
        builder: (_, state) =>
            LoginScreen(role: roleFromQuery(state.uri.queryParameters)),
      ),
      GoRoute(
        path: '/register',
        builder: (_, state) => RegisterScreen(
          role: roleFromQuery(state.uri.queryParameters) ?? UserRole.patient,
        ),
      ),
      GoRoute(path: '/consent', builder: (_, _) => const ConsentScreen()),
      GoRoute(path: '/status', builder: (_, _) => const HealthScreen()),
      for (final role in UserRole.values)
        GoRoute(
          path: homePath(role),
          builder: (_, _) => HomeScreen(role: role),
          routes: [
            if (role == UserRole.patient)
              GoRoute(
                path: 'records',
                builder: (_, _) => const MyRecordsScreen(),
              ),
            // M4: the patient's medications and personal reminders.
            if (role == UserRole.patient)
              GoRoute(
                path: 'medications',
                builder: (_, _) => const MyMedicationsScreen(),
              ),
            if (role == UserRole.patient)
              GoRoute(
                path: 'adherence',
                builder: (_, _) => const MyAdherenceScreen(),
              ),
            // M11: the daily food check-in and its one-time question.
            if (role == UserRole.patient)
              GoRoute(
                path: 'food',
                builder: (_, _) => const FoodCheckinScreen(),
                routes: [
                  GoRoute(
                    path: 'settings',
                    builder: (_, _) => const FoodSettingsScreen(),
                  ),
                ],
              ),
            // M13: today's mind exercise (ADR-039).
            if (role == UserRole.patient)
              GoRoute(path: 'mind', builder: (_, _) => const MindScreen()),
            // M6: rehabilitation for the patient, referrals for the
            // physiotherapist.
            if (role == UserRole.patient)
              GoRoute(
                path: 'rehabilitation',
                builder: (_, _) => const MyRehabScreen(),
              ),
            // M7: the patient's delivered instructions.
            if (role == UserRole.patient)
              GoRoute(
                path: 'instructions',
                builder: (_, _) => const MyInstructionsScreen(),
              ),
            if (role == UserRole.physiotherapist) ...[
              GoRoute(
                path: 'referrals',
                builder: (_, _) => const PhysioReferralsScreen(),
              ),
              // M16: the Patients tab (accepted referrals).
              GoRoute(
                path: 'patients',
                builder: (_, _) => const PhysioPatientsScreen(),
              ),
            ],
            // M16: the doctor's Requests tab (D2).
            if (role == UserRole.doctor)
              GoRoute(
                path: 'requests',
                builder: (_, _) => const DoctorRequestsScreen(),
              ),
            if (role == UserRole.doctor)
              GoRoute(
                path: 'physiotherapists',
                builder: (_, _) => const DirectoryScreen(),
              ),
            // Care relationships (M2): patients and doctors only.
            if (role != UserRole.physiotherapist) ...[
              GoRoute(
                path: role == UserRole.patient ? 'care-team' : 'patients',
                builder: (_, _) => CareListScreen(role: role),
                routes: [
                  // M3: a doctor opens one linked patient's records.
                  if (role == UserRole.doctor)
                    GoRoute(
                      path: ':patientId',
                      builder: (_, state) => PatientScreen(
                        patientId: state.pathParameters['patientId']!,
                      ),
                    ),
                ],
              ),
              GoRoute(
                path: 'invite',
                builder: (_, _) => InviteScreen(role: role),
              ),
              GoRoute(
                path: 'enter-code',
                builder: (_, _) => EnterCodeScreen(role: role),
              ),
            ],
          ],
        ),
      // M8: the notification center (every role).
      GoRoute(
        path: '/notifications',
        builder: (_, _) => const NotificationsScreen(),
      ),
      GoRoute(
        path: '/profile',
        builder: (_, _) => const ProfileScreen(),
        routes: [
          GoRoute(path: 'edit', builder: (_, _) => const EditProfileScreen()),
          GoRoute(path: 'about', builder: (_, _) => const AboutScreen()),
          // M12: assistant voice and elderly mode (every role).
          GoRoute(
            path: 'assistant',
            builder: (_, _) => const AssistantSettingsScreen(),
          ),
          GoRoute(
            path: 'password',
            builder: (_, _) => const ChangePasswordScreen(),
          ),
          GoRoute(
            path: 'deactivate',
            builder: (_, _) => const DeactivateAccountScreen(),
          ),
        ],
      ),
    ],
  );
  ref.onDispose(() {
    router.dispose();
    auth.dispose();
  });
  return router;
});
