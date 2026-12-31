import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

import '../../core/widgets/main_background.dart';
import '../../core/widgets/app_nav_bar.dart';
import '../../core/auth/session.dart';
import '../../core/l10n/locale_provider.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/time/clock.dart';
import '../../core/widgets/brand.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../assistant/assistant_settings.dart';
import '../assistant/assistant_view.dart';
import '../assistant/elderly_home.dart';
import '../auth/register_screen.dart' show roleName;
import '../dashboard/dashboard_sections.dart';
import '../dashboard/follow_up_section.dart';
import '../food/food_checkin_screens.dart';
import 'greeting.dart';
import 'week_summary.dart';
import '../medications/reminder_setup.dart';
import '../mind/mind_card.dart';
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
    // ADR-042: a doctor or physiotherapist waiting for approval sees a calm
    // notice instead of the dashboards and actions (the server refuses them).
    // They also wait while the profile is still loading, so a pending account
    // never asks for them.
    final pending = profile is ProviderProfile && profile.pendingApproval;
    final approvedClinician =
        !pending && !ref.watch(myProfileProvider).isLoading;
    // M12: elderly mode gives the patient a simpler Home (ADR-038).
    final simple =
        role == UserRole.patient &&
        ref.watch(assistantSettingsProvider.select((s) => s.elderlyMode));
    final adherenceLink = Align(
      alignment: AlignmentDirectional.centerStart,
      child: TextButton.icon(
        key: const Key('open-adherence'),
        onPressed: () => context.push('/patient/adherence'),
        icon: const Icon(Icons.insights_outlined),
        label: Text(l10n.adherenceTitle),
      ),
    );
    // The patient's other screens (each primary action at least 56 dp high,
    // UI/UX guide).
    final patientLinks = <Widget>[
      const SizedBox(height: 24),
      // Patient primary actions are at least 56 dp high (UI/UX guide).
      ConstrainedBox(
        constraints: const BoxConstraints(minHeight: 56),
        child: FilledButton.icon(
          key: const Key('open-care-team'),
          onPressed: () => context.push('/patient/care-team'),
          icon: const Icon(Icons.medical_services_outlined),
          label: Text(l10n.careTeamTitle, style: const TextStyle(fontSize: 18)),
        ),
      ),
      const SizedBox(height: 12),
      ConstrainedBox(
        constraints: const BoxConstraints(minHeight: 56),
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
      ConstrainedBox(
        constraints: const BoxConstraints(minHeight: 56),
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
      ConstrainedBox(
        constraints: const BoxConstraints(minHeight: 56),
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
      ConstrainedBox(
        constraints: const BoxConstraints(minHeight: 56),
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
      ConstrainedBox(
        constraints: const BoxConstraints(minHeight: 56),
        child: OutlinedButton.icon(
          key: const Key('patient-profile-button'),
          onPressed: () => context.push('/profile'),
          icon: const Icon(Icons.person_outline),
          label: Text(l10n.myProfile, style: const TextStyle(fontSize: 18)),
        ),
      ),
    ];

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

    return MainBackground(
      child: Scaffold(
        // M16: shown only when this screen is one of the role's tabs.
        bottomNavigationBar: const AppNavBar(),
        // M16: no title; the greeting below is the screen's heading, and
        // "Home" is the selected tab of the bar.
        appBar: AppBar(
          actions: [
            // M8: the notification center, for every role (FR-069, FR-070).
            // The profile is the bar's last tab, so it has no button here.
            const NotificationBell(),
          ],
        ),
        body: SafeArea(
          child: Stack(
            children: [
              // M12: asked once, on the patient's first launch. Kept outside
              // the list, which may drop items scrolled out of view.
              if (role == UserRole.patient) const LargerTextQuestion(),
              ListView(
                padding: AppSpace.screen,
                children: [
                  // M4: the dose a tapped notification was for, at the very top.
                  if (role == UserRole.patient) const AskedNowCard(),
                  // M16 (Figma): the greeting and today's date.
                  if (profile != null) ...[
                    _HomeHeader(profile: profile),
                    const SizedBox(height: 16),
                  ],
                  // M12: the spoken assistant (ADR-038).
                  if (role == UserRole.patient) const AssistantView(),
                  // Final M16 pass: medicines and exercises, last 7 days.
                  if (role == UserRole.patient) const WeekSummaryCards(),
                  // The role and demo chips are for doctors and
                  // physiotherapists; a patient's Home does not label them.
                  if (!simple && role != UserRole.patient) ...[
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
                  ],
                  if (pending) ...[
                    const PendingApprovalNotice(),
                    const SizedBox(height: 16),
                  ],
                  if (profile is ProviderProfile &&
                      !profile.profileCompleted) ...[
                    const ProfileIncompleteNotice(),
                    const SizedBox(height: 16),
                  ],
                  // M4: the patient's home shows today's doses.
                  if (role == UserRole.patient) ...[
                    const ReminderNotices(),
                    const TodaySection(),
                    // M11: once a day, "What did you eat today?" (ADR-037).
                    const FoodCheckinCard(),
                    // M13: "Fancy a little game today?", skippable (ADR-039).
                    const MindCard(),
                    if (!simple) adherenceLink,
                    // M12: elderly mode keeps the first screen short: the latest
                    // instruction, then everything else under "More".
                    if (simple) ...[
                      const LatestInstruction(),
                      MoreSection(children: [adherenceLink, ...patientLinks]),
                    ],
                  ],
                  // M8: what needs the professional's attention (FR-067, FR-068).
                  if (role == UserRole.doctor && approvedClinician)
                    const DoctorDashboardSection(),
                  // M14: early-warning follow-up suggestion (ADR-040).
                  if (role == UserRole.doctor && approvedClinician)
                    const FollowUpSection(),
                  if (role == UserRole.physiotherapist && approvedClinician)
                    const PhysiotherapistDashboardSection(),
                  if (role == UserRole.doctor && approvedClinician) ...[
                    // The dashboard card above ends with a 12 dp margin: 24 in all.
                    const SizedBox(height: AppSpace.m),
                    ConstrainedBox(
                      constraints: const BoxConstraints(minHeight: 56),
                      child: FilledButton.icon(
                        key: const Key('open-my-patients'),
                        onPressed: () => context.push('/doctor/patients'),
                        icon: const Icon(Icons.groups_outlined),
                        label: Text(l10n.myPatientsTitle),
                      ),
                    ),
                    const SizedBox(height: 12),
                    ConstrainedBox(
                      constraints: const BoxConstraints(minHeight: 56),
                      child: OutlinedButton.icon(
                        key: const Key('open-directory'),
                        onPressed: () =>
                            context.push('/doctor/physiotherapists'),
                        icon: const Icon(Icons.search),
                        label: Text(l10n.findPhysiotherapist),
                      ),
                    ),
                  ],
                  if (role == UserRole.physiotherapist &&
                      approvedClinician) ...[
                    // The dashboard card above ends with a 12 dp margin: 24 in all.
                    const SizedBox(height: AppSpace.m),
                    ConstrainedBox(
                      constraints: const BoxConstraints(minHeight: 56),
                      child: FilledButton.icon(
                        key: const Key('open-referrals'),
                        onPressed: () =>
                            context.push('/physiotherapist/referrals'),
                        icon: const Icon(Icons.assignment_outlined),
                        label: Text(l10n.myReferralsTitle),
                      ),
                    ),
                  ],
                  if (role == UserRole.patient && !simple) ...patientLinks,
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// "Good morning, Mrs. Sara" and today's date under it (M16, Figma). The
/// date is the patient's own day (profile time zone), as in the greeting.
class _HomeHeader extends ConsumerWidget {
  const _HomeHeader({required this.profile});

  final Profile profile;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final now = ref.watch(clockProvider)();
    final locale = Localizations.localeOf(context).toLanguageTag();
    final text = Theme.of(context).textTheme;
    return Semantics(
      header: true,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            homeGreeting(l10n, profile, now),
            key: const Key('greeting'),
            style: text.headlineMedium,
          ),
          const SizedBox(height: 4),
          Text(
            DateFormat.MMMMEEEEd(locale).format(homeDay(profile, now)),
            key: const Key('home-date'),
            style: text.bodyMedium?.copyWith(color: AppColors.muted),
          ),
        ],
      ),
    );
  }
}

/// Shown while the saved session is being loaded at start.
class SplashScreen extends StatelessWidget {
  const SplashScreen({super.key});

  @override
  Widget build(BuildContext context) => const Scaffold(
    body: SafeArea(
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          // M16: the logo while the session loads.
          BrandMark(size: 96),
          SizedBox(height: 24),
          LoadingView(),
        ],
      ),
    ),
  );
}
