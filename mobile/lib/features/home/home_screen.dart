import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/auth/session.dart';
import '../../core/theme/app_colors.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../auth/register_screen.dart' show roleName;

/// The home screen of each role. In M1 it is still empty; later milestones add
/// today's occurrences (patient), patients and referrals (doctor, physiotherapist).
class HomeScreen extends StatelessWidget {
  const HomeScreen({super.key, required this.role});
  final UserRole role;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Scaffold(
      appBar: AppBar(
        title: Text(l10n.homeTitle),
        actions: [
          TextButton.icon(
            key: const Key('open-profile'),
            style: TextButton.styleFrom(foregroundColor: AppColors.white),
            onPressed: () => context.push('/profile'),
            icon: const Icon(Icons.person_outline),
            label: Text(l10n.profileTitle),
          ),
        ],
      ),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(24),
          children: [
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: Chip(
                key: const Key('role-chip'),
                avatar: const Icon(Icons.badge_outlined),
                label: Text(roleName(l10n, role)),
              ),
            ),
            const SizedBox(height: 16),
            EmptyState(
              icon: switch (role) {
                UserRole.patient => Icons.medication_outlined,
                UserRole.doctor => Icons.groups_outlined,
                UserRole.physiotherapist => Icons.accessibility_new,
              },
              message: switch (role) {
                UserRole.patient => l10n.patientHomeEmpty,
                UserRole.doctor => l10n.doctorHomeEmpty,
                UserRole.physiotherapist => l10n.physiotherapistHomeEmpty,
              },
            ),
            if (role == UserRole.patient) ...[
              const SizedBox(height: 24),
              // Patient primary actions are at least 56 dp high (UI/UX guide).
              SizedBox(
                height: 56,
                child: OutlinedButton.icon(
                  key: const Key('patient-profile-button'),
                  onPressed: () => context.push('/profile'),
                  icon: const Icon(Icons.person_outline),
                  label: Text(
                    l10n.myProfile,
                    style: const TextStyle(fontSize: 18),
                  ),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

/// Shown while the saved session is being loaded at start.
class SplashScreen extends StatelessWidget {
  const SplashScreen({super.key});

  @override
  Widget build(BuildContext context) =>
      const Scaffold(body: SafeArea(child: LoadingView()));
}
