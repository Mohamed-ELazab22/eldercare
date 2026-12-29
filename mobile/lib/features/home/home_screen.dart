import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/auth/session.dart';
import '../../core/l10n/locale_provider.dart';
import '../../core/theme/app_colors.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../assistant/assistant_view.dart';
import '../auth/register_screen.dart' show roleName;
import '../dashboard/dashboard_sections.dart';
import '../food/food_checkin_screens.dart';
import '../medications/reminder_setup.dart';
import '../medications/today_section.dart';
import '../notifications/notifications_screen.dart';
import '../profile/profile_models.dart';
import '../profile/profile_repository.dart';
import '../profile/profile_widgets.dart';

/// The home screen of each role. M2 adds the care team (patient) and the
/// patient list (doctor); later milestones add today's occurrences (patient),
/// referrals (doctor, physiotherapist), and in M8 the notification bell and
/// the professionals' dashboards.
class HomeScreen extends ConsumerWidget {
  const HomeScreen({super.key, required this.role});
  final UserRole role;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final profile = ref.watch(myProfileProvider).value;

    // A patient's saved language becomes the app language when that user's
    // profile first loads (not again on every reload).
    ref.listen(myProfileProvider, (previous, next) {
      final loaded = next.value;
      if (loaded is PatientProfile &&
          previous?.value?.userId != loaded.userId) {
        ref
            .read(localeProvider.notifier)
            .setLocale(Locale(loaded.preferredLanguage));
      }
    });

    return Scaffold(
      appBar: AppBar(
        title: Text(l10n.homeTitle),
        actions: [
          // M8: the notification center, for every role (FR-069, FR-070).
          const NotificationBell(),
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
            // M4: the dose a tapped notification was for, at the very top.
            if (role == UserRole.patient) const AskedNowCard(),
            // M12: the spoken assistant (ADR-038).
            if (role == UserRole.patient) const AssistantView(),
            if (profile != null) ...[
              Text(
                l10n.helloName(profile.fullName),
                key: const Key('greeting'),
                style: Theme.of(context).textTheme.headlineSmall,
              ),
              const SizedBox(height: 8),
            ],
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                Chip(
                  key: const Key('role-chip'),
                  avatar: const Icon(Icons.badge_outlined),
                  label: Text(roleName(l10n, role)),
                ),
                if (profile is ProviderProfile && profile.isDemoAccount)
                  const DemoBadge(),
              ],
            ),
            const SizedBox(height: 16),
            if (profile is ProviderProfile && !profile.profileCompleted) ...[
              const ProfileIncompleteNotice(),
              const SizedBox(height: 16),
            ],
            // M4: the patient's home shows today's doses.
            if (role == UserRole.patient) ...[
              const ReminderNotices(),
              const TodaySection(),
              // M11: once a day, "What did you eat today?" (ADR-037).
              const FoodCheckinCard(),
              Align(
                alignment: AlignmentDirectional.centerStart,
                child: TextButton.icon(
                  key: const Key('open-adherence'),
                  onPressed: () => context.push('/patient/adherence'),
                  icon: const Icon(Icons.insights_outlined),
                  label: Text(l10n.adherenceTitle),
                ),
              ),
            ],
            // M8: what needs the professional's attention (FR-067, FR-068).
            if (role == UserRole.doctor) const DoctorDashboardSection(),
            if (role == UserRole.physiotherapist)
              const PhysiotherapistDashboardSection(),
            if (role == UserRole.doctor) ...[
              const SizedBox(height: 24),
              SizedBox(
                height: 56,
                child: FilledButton.icon(
                  key: const Key('open-my-patients'),
                  onPressed: () => context.push('/doctor/patients'),
                  icon: const Icon(Icons.groups_outlined),
                  label: Text(l10n.myPatientsTitle),
                ),
              ),
              const SizedBox(height: 12),
              SizedBox(
                height: 56,
                child: OutlinedButton.icon(
                  key: const Key('open-directory'),
                  onPressed: () => context.push('/doctor/physiotherapists'),
                  icon: const Icon(Icons.search),
                  label: Text(l10n.findPhysiotherapist),
                ),
              ),
            ],
            if (role == UserRole.physiotherapist) ...[
              const SizedBox(height: 24),
              SizedBox(
                height: 56,
                child: FilledButton.icon(
                  key: const Key('open-referrals'),
                  onPressed: () => context.push('/physiotherapist/referrals'),
                  icon: const Icon(Icons.assignment_outlined),
                  label: Text(l10n.myReferralsTitle),
                ),
              ),
            ],
            if (role == UserRole.patient) ...[
              const SizedBox(height: 24),
              // Patient primary actions are at least 56 dp high (UI/UX guide).
              SizedBox(
                height: 56,
                child: FilledButton.icon(
                  key: const Key('open-care-team'),
                  onPressed: () => context.push('/patient/care-team'),
                  icon: const Icon(Icons.medical_services_outlined),
                  label: Text(
                    l10n.careTeamTitle,
                    style: const TextStyle(fontSize: 18),
                  ),
                ),
              ),
              const SizedBox(height: 12),
              SizedBox(
                height: 56,
                child: FilledButton.icon(
                  key: const Key('open-my-medications'),
                  onPressed: () => context.push('/patient/medications'),
                  icon: const Icon(Icons.medication_outlined),
                  label: Text(
                    l10n.myMedicationsTitle,
                    style: const TextStyle(fontSize: 18),
                  ),
                ),
              ),
              const SizedBox(height: 12),
              SizedBox(
                height: 56,
                child: FilledButton.icon(
                  key: const Key('open-my-instructions'),
                  onPressed: () => context.push('/patient/instructions'),
                  icon: const Icon(Icons.description_outlined),
                  label: Text(
                    l10n.myInstructions,
                    style: const TextStyle(fontSize: 18),
                  ),
                ),
              ),
              const SizedBox(height: 12),
              SizedBox(
                height: 56,
                child: FilledButton.icon(
                  key: const Key('open-my-rehabilitation'),
                  onPressed: () => context.push('/patient/rehabilitation'),
                  icon: const Icon(Icons.accessibility_new),
                  label: Text(
                    l10n.myRehabilitation,
                    style: const TextStyle(fontSize: 18),
                  ),
                ),
              ),
              const SizedBox(height: 12),
              SizedBox(
                height: 56,
                child: FilledButton.icon(
                  key: const Key('open-my-records'),
                  onPressed: () => context.push('/patient/records'),
                  icon: const Icon(Icons.folder_shared_outlined),
                  label: Text(
                    l10n.myRecordsTitle,
                    style: const TextStyle(fontSize: 18),
                  ),
                ),
              ),
              const SizedBox(height: 12),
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
