import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/auth/session.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import 'care_models.dart';
import 'care_repository.dart';
import 'care_widgets.dart';

/// Create an invitation code (FR-011) and see the open ones.
///
/// A patient chooses the scopes the doctor gets on acceptance (FR-013); none
/// is allowed. A doctor's code carries no scopes: the patient chooses later.
class InviteScreen extends ConsumerStatefulWidget {
  const InviteScreen({super.key, required this.role});
  final UserRole role;

  @override
  ConsumerState<InviteScreen> createState() => _InviteScreenState();
}

class _InviteScreenState extends ConsumerState<InviteScreen> {
  final _scopes = <Scope>{};
  Invitation? _created;
  bool _busy = false;
  Object? _error;

  bool get _isPatient => widget.role == UserRole.patient;

  Future<void> _create() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final invitation = await ref
          .read(careRepositoryProvider)
          .createInvitation(scopes: _isPatient ? _scopes.toList() : null);
      if (!mounted) return;
      setState(() => _created = invitation);
      ref.invalidate(myInvitationsProvider);
    } catch (e) {
      if (mounted) setState(() => _error = e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Scaffold(
      appBar: AppBar(
        title: AppBarTitle(_isPatient ? l10n.inviteDoctor : l10n.invitePatient),
      ),
      body: SafeArea(
        child: ListView(
          padding: AppSpace.screen,
          children: [
            Text(
              _isPatient ? l10n.invitePatientIntro : l10n.inviteDoctorIntro,
              style: Theme.of(context).textTheme.bodyLarge,
            ),
            if (_isPatient) ...[
              const SizedBox(height: 16),
              Text(
                l10n.chooseScopesTitle,
                style: Theme.of(context).textTheme.titleMedium,
              ),
              ScopeSwitches(
                selected: _scopes,
                onChanged: _busy
                    ? null
                    : (scope, on) => setState(
                        () => on ? _scopes.add(scope) : _scopes.remove(scope),
                      ),
              ),
              Text(l10n.noScopesHint),
            ],
            const SizedBox(height: 16),
            SubmitButton(
              key: const Key('create-code'),
              label: l10n.createCode,
              busy: _busy,
              onPressed: _create,
              height: _isPatient ? 56 : 48,
            ),
            if (_error != null) ...[
              const SizedBox(height: 12),
              ErrorMessage(errorMessage(l10n, _error!)),
            ],
            if (_created != null) ...[
              const SizedBox(height: 16),
              CodeCard(_created!),
            ],
            const SizedBox(height: 24),
            Text(
              l10n.openInvitations,
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const SizedBox(height: 8),
            OpenInvitationsList(
              onCancelled: (id) {
                if (_created?.id == id) setState(() => _created = null);
              },
            ),
          ],
        ),
      ),
    );
  }
}

/// The open invitation codes, each with "Cancel" (used by the invite screen
/// and the doctor's Requests tab, M16).
class OpenInvitationsList extends ConsumerWidget {
  const OpenInvitationsList({super.key, this.onCancelled});

  /// Told which invitation was cancelled.
  final ValueChanged<String>? onCancelled;

  Future<void> _cancel(
    BuildContext context,
    WidgetRef ref,
    Invitation invitation,
  ) async {
    final l10n = AppLocalizations.of(context);
    final messenger = ScaffoldMessenger.of(context);
    final confirmed = await confirmAction(
      context,
      message: l10n.cancelInvitationConfirm,
      confirmLabel: l10n.cancelInvitation,
      confirmKey: 'confirm-cancel-invitation',
    );
    if (!confirmed) return;
    try {
      await ref.read(careRepositoryProvider).cancelInvitation(invitation.id);
      onCancelled?.call(invitation.id);
      messenger.showSnackBar(SnackBar(content: Text(l10n.invitationCancelled)));
    } catch (e) {
      messenger.showSnackBar(SnackBar(content: Text(errorMessage(l10n, e))));
    }
    ref.invalidate(myInvitationsProvider);
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final invitations = ref.watch(myInvitationsProvider);
    final children = invitations.when(
      loading: () => const [LoadingView()],
      error: (e, _) => [
        ErrorView(
          message: errorMessage(l10n, e),
          onRetry: () => ref.invalidate(myInvitationsProvider),
        ),
      ],
      data: (items) {
        final open = items.where((i) => i.isOpen).toList();
        if (open.isEmpty) return [Text(l10n.noOpenInvitations)];
        return [
          for (final invitation in open)
            Card(
              key: Key('open-invitation-${invitation.id}'),
              child: ListTile(
                title: Directionality(
                  textDirection: TextDirection.ltr,
                  child: Text(
                    invitation.code,
                    textAlign: TextAlign.start,
                    style: const TextStyle(letterSpacing: 2),
                  ),
                ),
                subtitle: Text(
                  l10n.codeValidUntil(
                    formatDateTime(context, invitation.expiresAt),
                  ),
                ),
                trailing: IconButton(
                  key: Key('cancel-invitation-${invitation.id}'),
                  tooltip: l10n.cancelInvitation,
                  icon: const Icon(Icons.close),
                  onPressed: () => _cancel(context, ref, invitation),
                ),
              ),
            ),
        ];
      },
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: children,
    );
  }
}
