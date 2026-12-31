import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/theme/app_colors.dart';
import '../../l10n/app_localizations.dart';
import 'profile_repository.dart';

/// FR-007: professional accounts are demo accounts; qualifications are not verified.
class DemoBadge extends StatelessWidget {
  const DemoBadge({super.key});

  @override
  Widget build(BuildContext context) {
    return Chip(
      key: const Key('demo-badge'),
      avatar: const Icon(Icons.science_outlined, color: AppColors.warning),
      label: Text(AppLocalizations.of(context).demoBadge),
      backgroundColor: AppColors.warningBg,
      side: const BorderSide(color: AppColors.warning),
    );
  }
}

/// FR-006: shown to a doctor or physiotherapist until the profile is complete.
class ProfileIncompleteNotice extends StatelessWidget {
  const ProfileIncompleteNotice({super.key});

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Card(
      key: const Key('profile-incomplete'),
      color: AppColors.soft,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Icon(
                  Icons.warning_amber_rounded,
                  color: AppColors.warning,
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    l10n.profileIncompleteTitle,
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Text(l10n.profileIncompleteBody),
            const SizedBox(height: 8),
            Align(
              alignment: AlignmentDirectional.centerEnd,
              child: FilledButton(
                key: const Key('complete-profile'),
                onPressed: () => context.push('/profile/edit'),
                child: Text(l10n.editProfile),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// ADR-042: shown on the Home of a doctor or physiotherapist whose account is
/// not approved yet. Calm on purpose: nothing is wrong, the account is waiting.
class PendingApprovalNotice extends ConsumerWidget {
  const PendingApprovalNotice({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    return Card(
      key: const Key('pending-approval'),
      color: AppColors.soft,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Icon(Icons.hourglass_empty, color: AppColors.primary),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    l10n.pendingApprovalTitle,
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Text(l10n.pendingApprovalBody),
            const SizedBox(height: 8),
            // Reloads the profile: after an approval the Home opens at once.
            Align(
              alignment: AlignmentDirectional.centerEnd,
              child: TextButton.icon(
                key: const Key('check-approval'),
                onPressed: () => ref.invalidate(myProfileProvider),
                icon: const Icon(Icons.refresh),
                label: Text(l10n.pendingApprovalRefresh),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
