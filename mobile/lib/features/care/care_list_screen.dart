import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/widgets/main_background.dart';
import '../../core/text/bidi.dart';
import '../../core/widgets/app_nav_bar.dart';
import '../../core/text/names.dart';
import '../../core/api/error_messages.dart';
import '../../core/auth/session.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../profile/profile_models.dart';
import '../profile/profile_repository.dart';
import '../profile/profile_widgets.dart';
import 'care_models.dart';
import 'care_repository.dart';
import 'care_widgets.dart';

/// A patient's care team (linked doctors, four scope switches each) or a
/// doctor's patients (what each patient shares). Either side can end a
/// relationship (FR-015, FR-016).
///
/// The switches only show what the server confirmed: a tap sends the new set
/// of scopes and the switch moves when the answer arrives. The backend applies
/// the change to the doctor's next request.
class CareListScreen extends ConsumerWidget {
  const CareListScreen({super.key, required this.role});
  final UserRole role;

  bool get _isPatient => role == UserRole.patient;

  Future<void> _open(BuildContext context, WidgetRef ref, String screen) async {
    await context.push('/${role.apiName}/$screen');
    // Back from inviting or entering a code: the list may have changed.
    ref.invalidate(myRelationshipsProvider);
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final relationships = ref.watch(myRelationshipsProvider);
    final profile = ref.watch(myProfileProvider).value;
    final buttonHeight = _isPatient ? 56.0 : 48.0;

    return MainBackground(
      child: Scaffold(
        // M16: shown only when this screen is one of the role's tabs.
        bottomNavigationBar: const AppNavBar(),
        appBar: AppBar(
          title: AppBarTitle(
            _isPatient ? l10n.careTeamTitle : l10n.myPatientsTitle,
          ),
        ),
        body: SafeArea(
          child: RefreshIndicator(
            onRefresh: () => ref.refresh(myRelationshipsProvider.future),
            child: ListView(
              padding: AppSpace.screen,
              children: [
                if (profile is ProviderProfile &&
                    !profile.profileCompleted) ...[
                  const ProfileIncompleteNotice(),
                  const SizedBox(height: 16),
                ],
                SizedBox(
                  height: buttonHeight,
                  child: FilledButton.icon(
                    key: const Key('open-invite'),
                    onPressed: () => _open(context, ref, 'invite'),
                    icon: const Icon(Icons.qr_code_2),
                    label: Text(
                      _isPatient ? l10n.inviteDoctor : l10n.invitePatient,
                      style: const TextStyle(fontSize: 18),
                    ),
                  ),
                ),
                const SizedBox(height: 8),
                SizedBox(
                  height: buttonHeight,
                  child: OutlinedButton.icon(
                    key: const Key('open-enter-code'),
                    onPressed: () => _open(context, ref, 'enter-code'),
                    icon: const Icon(Icons.keyboard),
                    label: Text(
                      l10n.enterCode,
                      style: const TextStyle(fontSize: 18),
                    ),
                  ),
                ),
                const SizedBox(height: 24),
                ...relationships.when(
                  loading: () => const [LoadingView()],
                  error: (e, _) => [
                    ErrorView(
                      message: errorMessage(l10n, e),
                      onRetry: () => ref.invalidate(myRelationshipsProvider),
                    ),
                  ],
                  data: (items) => items.isEmpty
                      ? [
                          EmptyState(
                            icon: _isPatient
                                ? Icons.medical_services_outlined
                                : Icons.groups_outlined,
                            message: _isPatient
                                ? l10n.careTeamEmpty
                                : l10n.myPatientsEmpty,
                          ),
                        ]
                      : [
                          for (final relationship in items)
                            _RelationshipCard(
                              key: Key('relationship-${relationship.id}'),
                              relationship: relationship,
                              viewerIsPatient: _isPatient,
                            ),
                        ],
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _RelationshipCard extends ConsumerStatefulWidget {
  const _RelationshipCard({
    super.key,
    required this.relationship,
    required this.viewerIsPatient,
  });

  final CareRelationship relationship;
  final bool viewerIsPatient;

  @override
  ConsumerState<_RelationshipCard> createState() => _RelationshipCardState();
}

class _RelationshipCardState extends ConsumerState<_RelationshipCard> {
  /// What the server last confirmed.
  late Set<Scope> _scopes = widget.relationship.scopes.toSet();
  bool _busy = false;

  @override
  void didUpdateWidget(_RelationshipCard old) {
    super.didUpdateWidget(old);
    if (old.relationship != widget.relationship) {
      _scopes = widget.relationship.scopes.toSet();
    }
  }

  String get _id => widget.relationship.id;

  Future<void> _setScope(Scope scope, bool on) async {
    final l10n = AppLocalizations.of(context);
    final messenger = ScaffoldMessenger.of(context);
    final wanted = {..._scopes};
    on ? wanted.add(scope) : wanted.remove(scope);
    setState(() => _busy = true);
    try {
      final updated = await ref
          .read(careRepositoryProvider)
          .setScopes(_id, wanted.toList());
      if (mounted) setState(() => _scopes = updated.scopes.toSet());
      messenger.showSnackBar(SnackBar(content: Text(l10n.scopesSaved)));
    } catch (e) {
      messenger.showSnackBar(SnackBar(content: Text(errorMessage(l10n, e))));
      // For example the doctor ended the relationship meanwhile.
      ref.invalidate(myRelationshipsProvider);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _end() async {
    final l10n = AppLocalizations.of(context);
    final messenger = ScaffoldMessenger.of(context);
    final name = widget.relationship.counterpart.fullName;
    final confirmed = await confirmAction(
      context,
      message: widget.viewerIsPatient
          ? l10n.endRelationshipConfirmPatient(isolatedPart(name))
          : l10n.endRelationshipConfirmDoctor(isolatedPart(name)),
      confirmLabel: l10n.endRelationship,
      confirmKey: 'confirm-end-relationship',
    );
    if (!confirmed || !mounted) return;
    setState(() => _busy = true);
    try {
      await ref.read(careRepositoryProvider).terminate(_id);
      messenger.showSnackBar(SnackBar(content: Text(l10n.relationshipEnded)));
    } catch (e) {
      messenger.showSnackBar(SnackBar(content: Text(errorMessage(l10n, e))));
    }
    if (mounted) setState(() => _busy = false);
    ref.invalidate(myRelationshipsProvider);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final person = widget.relationship.counterpart;
    final textTheme = Theme.of(context).textTheme;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              // M16: the patient sees «د/» / "Dr." before a professional.
              widget.viewerIsPatient
                  ? doctorTitled(l10n, person.fullName)
                  : person.fullName,
              style: textTheme.titleLarge,
            ),
            const SizedBox(height: 4),
            if (widget.viewerIsPatient) ...[
              if (person.specialty != null)
                Text(specialtyLabel(l10n, person.specialty!)),
              if (person.isDemoAccount) ...[
                const SizedBox(height: 8),
                const DemoBadge(),
              ],
              const SizedBox(height: 12),
              Text(l10n.sharedWithDoctor, style: textTheme.titleMedium),
              ScopeSwitches(
                keyPrefix: 'scope-$_id',
                selected: _scopes,
                onChanged: _busy ? null : _setScope,
              ),
            ] else ...[
              Text(_ageAndGender(l10n, person)),
              const SizedBox(height: 12),
              Text(l10n.sharedByPatient, style: textTheme.titleMedium),
              const SizedBox(height: 8),
              ScopeChips(widget.relationship.scopes),
              if (widget.relationship.active) ...[
                const SizedBox(height: 12),
                SizedBox(
                  height: 48,
                  child: FilledButton.icon(
                    key: Key('open-patient-$_id'),
                    onPressed: () =>
                        context.push('/doctor/patients/${person.userId}'),
                    icon: const Icon(Icons.folder_shared_outlined),
                    label: Text(l10n.openPatientRecords),
                  ),
                ),
              ],
            ],
            const SizedBox(height: 12),
            Align(
              alignment: AlignmentDirectional.centerEnd,
              child: TextButton.icon(
                key: Key('end-relationship-$_id'),
                style: TextButton.styleFrom(
                  foregroundColor: AppColors.alert,
                  minimumSize: const Size(48, 48),
                ),
                onPressed: _busy ? null : _end,
                icon: const Icon(Icons.link_off),
                label: Text(l10n.endRelationship),
              ),
            ),
          ],
        ),
      ),
    );
  }

  String _ageAndGender(AppLocalizations l10n, Counterpart person) => [
    if (person.age != null) l10n.ageYears(person.age!),
    if (person.gender == 'male') l10n.genderMale,
    if (person.gender == 'female') l10n.genderFemale,
  ].join(' · ');
}
