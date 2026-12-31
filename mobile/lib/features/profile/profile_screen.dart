import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

import '../../core/widgets/main_background.dart';
import '../../core/text/names.dart';
import '../../core/widgets/app_nav_bar.dart';
import '../../core/api/error_messages.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../auth/auth_controller.dart';
import '../auth/register_screen.dart' show roleName;
import 'profile_models.dart';
import 'profile_repository.dart';
import 'profile_widgets.dart';

/// The user's profile and account actions (UI/UX guide: Profile).
class ProfileScreen extends ConsumerWidget {
  const ProfileScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final profile = ref.watch(myProfileProvider);
    return MainBackground(
      child: Scaffold(
        // M16: shown only when this screen is one of the role's tabs.
        bottomNavigationBar: const AppNavBar(),
        appBar: AppBar(
          title: AppBarTitle(l10n.profileTitle),
          actions: const [LanguageSwitchButton()],
        ),
        body: SafeArea(
          child: ListView(
            padding: AppSpace.screen,
            children: [
              // Only this part depends on the server; the account buttons below
              // always work (for example, logging out while offline).
              ...profile.when(
                loading: () => const [LoadingView()],
                error: (e, _) => [
                  ErrorView(
                    message: errorMessage(l10n, e),
                    onRetry: () => ref.invalidate(myProfileProvider),
                  ),
                ],
                data: (p) => _profileSection(context, l10n, p),
              ),
              // M16 (Figma): "Display and voice", then "Account".
              _SectionTitle(l10n.profileDisplaySection),
              OutlinedButton.icon(
                key: const Key('open-assistant-settings'),
                onPressed: () => context.push('/profile/assistant'),
                icon: const Icon(Icons.record_voice_over_outlined),
                label: Text(l10n.openAssistantSettings),
              ),
              _SectionTitle(l10n.profileAccountSection),
              OutlinedButton.icon(
                key: const Key('change-password'),
                onPressed: () => context.push('/profile/password'),
                icon: const Icon(Icons.lock_outline),
                label: Text(l10n.changePassword),
              ),
              const SizedBox(height: 12),
              OutlinedButton.icon(
                key: const Key('open-about'),
                onPressed: () => context.push('/profile/about'),
                icon: const Icon(Icons.info_outline),
                label: Text(l10n.aboutTitle),
              ),
              const SizedBox(height: 12),
              OutlinedButton.icon(
                key: const Key('logout'),
                onPressed: () =>
                    ref.read(authControllerProvider.notifier).logout(),
                icon: const Icon(Icons.logout),
                label: Text(l10n.logout),
              ),
              const SizedBox(height: 24),
              OutlinedButton.icon(
                key: const Key('deactivate'),
                style: OutlinedButton.styleFrom(
                  foregroundColor: AppColors.alert,
                ),
                onPressed: () => context.push('/profile/deactivate'),
                icon: const Icon(Icons.person_off_outlined),
                label: Text(l10n.deactivateAccount),
              ),
            ],
          ),
        ),
      ),
    );
  }

  List<Widget> _profileSection(
    BuildContext context,
    AppLocalizations l10n,
    Profile p,
  ) => [
    // M16 (Figma): a person card with the name as others address them.
    Card(
      key: const Key('person-card'),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            ExcludeSemantics(
              child: CircleAvatar(
                radius: 32,
                backgroundColor: AppColors.soft,
                foregroundColor: AppColors.primary,
                child: Text(
                  p.fullName.trim().isEmpty ? '?' : p.fullName.trim()[0],
                  style: const TextStyle(
                    fontSize: 26,
                    fontWeight: FontWeight.bold,
                  ),
                ),
              ),
            ),
            const SizedBox(width: 16),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    switch (p) {
                      PatientProfile(:final gender) => patientTitled(
                        l10n,
                        p.fullName,
                        gender,
                      ),
                      _ => doctorTitled(l10n, p.fullName),
                    },
                    key: const Key('person-name'),
                    style: Theme.of(context).textTheme.titleLarge
                        ?.copyWith(fontWeight: FontWeight.bold),
                  ),
                  const SizedBox(height: 4),
                  Text(p.email),
                  const SizedBox(height: 8),
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      Chip(
                        avatar: const Icon(Icons.badge_outlined),
                        label: Text(roleName(l10n, p.role)),
                      ),
                      if (p is ProviderProfile && p.isDemoAccount)
                        const DemoBadge(),
                    ],
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    ),
    const SizedBox(height: 16),
    if (p is ProviderProfile && !p.profileCompleted) ...[
      const ProfileIncompleteNotice(),
      const SizedBox(height: 16),
    ],
    Card(
      child: Column(
        children: switch (p) {
          PatientProfile() => _patientDetails(context, l10n, p),
          ProviderProfile() => _providerDetails(l10n, p),
        },
      ),
    ),
    const SizedBox(height: 24),
    FilledButton.icon(
      key: const Key('edit-profile'),
      onPressed: () => context.push('/profile/edit'),
      icon: const Icon(Icons.edit_outlined),
      label: Text(l10n.editProfile),
    ),
  ];

  List<Widget> _patientDetails(
    BuildContext context,
    AppLocalizations l10n,
    PatientProfile p,
  ) {
    final contact = p.emergencyContact;
    final locale = Localizations.localeOf(context).toLanguageTag();
    return [
      _Detail(
        l10n.fieldDateOfBirth,
        p.dateOfBirth == null
            ? l10n.notSet
            : DateFormat.yMMMMd(locale).format(p.dateOfBirth!),
      ),
      _Detail(l10n.fieldGender, genderLabel(l10n, p.gender)),
      _Detail(l10n.fieldLanguage, languageLabel(l10n, p.preferredLanguage)),
      _Detail(l10n.fieldTimezone, p.timezone),
      _Detail(
        l10n.emergencyContactTitle,
        contact == null
            ? l10n.notSet
            : [
                contact.name,
                contact.phone,
                if (contact.relationship != null) contact.relationship!,
              ].join(' · '),
      ),
    ];
  }

  List<Widget> _providerDetails(AppLocalizations l10n, ProviderProfile p) => [
    _Detail(
      l10n.fieldSpecialty,
      p.specialty == null ? l10n.notSet : specialtyLabel(l10n, p.specialty!),
    ),
    _Detail(l10n.fieldInstitution, p.demoInstitution ?? l10n.notSet),
  ];
}

String genderLabel(AppLocalizations l10n, String? gender) => switch (gender) {
  'male' => l10n.genderMale,
  'female' => l10n.genderFemale,
  _ => l10n.notSet,
};

String languageLabel(AppLocalizations l10n, String code) =>
    code == 'ar' ? l10n.languageArabic : l10n.languageEnglish;

class _SectionTitle extends StatelessWidget {
  const _SectionTitle(this.text);
  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(top: 24, bottom: 8),
    child: Semantics(
      header: true,
      child: Text(
        text,
        style: Theme.of(context).textTheme.titleMedium
            ?.copyWith(fontWeight: FontWeight.bold),
      ),
    ),
  );
}

class _Detail extends StatelessWidget {
  const _Detail(this.label, this.value);
  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    return ListTile(
      title: Text(label, style: Theme.of(context).textTheme.bodySmall),
      subtitle: Text(value, style: Theme.of(context).textTheme.bodyLarge),
    );
  }
}
