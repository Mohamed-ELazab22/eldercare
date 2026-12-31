import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/widgets/main_background.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/widgets/app_nav_bar.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import 'care_repository.dart';
import 'invite_screen.dart' show OpenInvitationsList;

/// The doctor's Requests tab (M16, D2): the existing invitation screens in one
/// place. There is no inbox: a link starts when one side enters the other's
/// code (M2), so this tab offers "Enter a code", "Invite a patient", and the
/// codes still open.
class DoctorRequestsScreen extends ConsumerWidget {
  const DoctorRequestsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    Future<void> open(String screen) async {
      await context.push('/doctor/$screen');
      // Back from inviting or entering a code: the lists may have changed.
      ref.invalidate(myInvitationsProvider);
      ref.invalidate(myRelationshipsProvider);
    }

    return MainBackground(
      child: Scaffold(
        appBar: AppBar(title: AppBarTitle(l10n.navRequests)),
        bottomNavigationBar: const AppNavBar(),
        body: SafeArea(
          child: RefreshIndicator(
            onRefresh: () => ref.refresh(myInvitationsProvider.future),
            child: ListView(
              padding: AppSpace.screen,
              children: [
                Text(l10n.requestsIntro),
                const SizedBox(height: 16),
                ConstrainedBox(
                  constraints: const BoxConstraints(minHeight: 48),
                  child: FilledButton.icon(
                    key: const Key('requests-enter-code'),
                    onPressed: () => open('enter-code'),
                    icon: const Icon(Icons.keyboard),
                    label: Text(l10n.enterCode),
                  ),
                ),
                const SizedBox(height: 8),
                ConstrainedBox(
                  constraints: const BoxConstraints(minHeight: 48),
                  child: OutlinedButton.icon(
                    key: const Key('requests-invite'),
                    onPressed: () => open('invite'),
                    icon: const Icon(Icons.qr_code_2),
                    label: Text(l10n.invitePatient),
                  ),
                ),
                const SizedBox(height: 24),
                Text(
                  l10n.openInvitations,
                  style: Theme.of(context).textTheme.titleMedium,
                ),
                const SizedBox(height: 8),
                const OpenInvitationsList(),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
