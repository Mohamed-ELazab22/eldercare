import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../auth/auth_controller.dart';
import '../care/care_models.dart' show CareRelationship, Scope;
import '../medications/patient_medications_screen.dart';
import '../instructions/instructions_screens.dart';
import '../rehab/rehab_screens.dart';
import '../care/care_repository.dart';
import '../care/care_widgets.dart' show ScopeChips;
import '../progress/progress_repository.dart';
import '../progress/progress_screen.dart';
import 'record_widgets.dart';
import 'records_screen.dart';

/// A doctor's view of one linked patient, opened from "My patients".
///
/// The scopes come from the doctor's relationship with the patient, read
/// again when the screen opens so a change the patient just made is seen.
/// Sections the patient has not shared stay visible as "Not shared by the
/// patient" and are never requested. The backend checks every request again.
class PatientScreen extends ConsumerStatefulWidget {
  const PatientScreen({super.key, required this.patientId});
  final String patientId;

  @override
  ConsumerState<PatientScreen> createState() => _PatientScreenState();
}

class _PatientScreenState extends ConsumerState<PatientScreen> {
  @override
  void initState() {
    super.initState();
    // Fresh scopes (the list screen below may have loaded them earlier).
    scheduleMicrotask(() {
      if (mounted) ref.invalidate(myRelationshipsProvider);
    });
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final auth = ref.watch(authControllerProvider);
    final relationships = ref.watch(myRelationshipsProvider);
    final relationship = relationships.value
        ?.where((r) => r.active && r.counterpart.userId == widget.patientId)
        .firstOrNull;

    return Scaffold(
      appBar: AppBar(
        title: AppBarTitle(relationship?.counterpart.fullName ?? l10n.patientTitle),
      ),
      body: SafeArea(child: _body(context, auth, relationships, relationship)),
    );
  }

  Widget _body(
    BuildContext context,
    AuthState auth,
    AsyncValue<List<CareRelationship>> relationships,
    CareRelationship? relationship,
  ) {
    final l10n = AppLocalizations.of(context);
    if (auth is! SignedIn) return const SizedBox.shrink();
    if (!relationships.hasValue) {
      final error = relationships.error;
      return error == null
          ? const LoadingView()
          : ErrorView(
              message: errorMessage(l10n, error),
              onRetry: () => ref.invalidate(myRelationshipsProvider),
            );
    }
    if (relationship == null) {
      // Ended, or never linked.
      return Padding(
        padding: const EdgeInsets.all(16),
        child: EmptyState(icon: Icons.link_off, message: l10n.patientNoAccess),
      );
    }
    return RefreshIndicator(
      onRefresh: () => ref.refresh(myRelationshipsProvider.future),
      child: ListView(
        padding: AppSpace.screen,
        children: [
          Text(
            l10n.sharedByPatient,
            style: Theme.of(context).textTheme.titleMedium,
          ),
          const SizedBox(height: 8),
          ScopeChips(relationship.scopes),
          const SizedBox(height: 16),
          RecordsOverview(
            patientId: widget.patientId,
            viewer: RecordsViewer(userId: auth.user.id, role: auth.user.role),
            shared: relationship.scopes.toSet(),
          ),
          // M4: medications, shared reminders and adherence. Locked, and
          // never requested, without the medications scope.
          SectionTile(
            key: const Key('section-medications'),
            icon: Icons.medication_outlined,
            label: l10n.sectionMedications,
            shared: relationship.scopes.contains(Scope.medications),
            onOpen: () => Navigator.of(context).push(
              MaterialPageRoute<void>(
                builder: (_) => PatientMedicationsScreen(
                  patientId: widget.patientId,
                  doctorId: auth.user.id,
                ),
              ),
            ),
          ),
          // M7: the doctor's own instructions; they need the relationship
          // only, no consent scope.
          SectionTile(
            key: const Key('section-instructions'),
            icon: Icons.description_outlined,
            label: l10n.instructionsTitle,
            shared: true,
            onOpen: () => Navigator.of(context).push(
              MaterialPageRoute<void>(
                builder: (_) => DoctorInstructionsScreen(
                  patientId: widget.patientId,
                  rehabilitationShared: relationship.scopes.contains(
                    Scope.rehabilitation,
                  ),
                ),
              ),
            ),
          ),
          // M8: weekly adherence, pain and events, each part within the
          // scopes the patient shares (the backend leaves the others out).
          SectionTile(
            key: const Key('section-progress'),
            icon: Icons.insights_outlined,
            label: l10n.progressTitle,
            shared:
                relationship.scopes.contains(Scope.medications) ||
                relationship.scopes.contains(Scope.rehabilitation),
            onOpen: () => Navigator.of(context).push(
              MaterialPageRoute<void>(
                builder: (_) => PatientProgressScreen(
                  source: PatientSource(widget.patientId),
                  patientName: relationship.counterpart.fullName,
                ),
              ),
            ),
          ),
          // M6: referrals to physiotherapists and their plans.
          SectionTile(
            key: const Key('section-rehabilitation'),
            icon: Icons.accessibility_new,
            label: l10n.sectionRehabilitation,
            shared: relationship.scopes.contains(Scope.rehabilitation),
            onOpen: () => Navigator.of(context).push(
              MaterialPageRoute<void>(
                builder: (_) => PatientRehabScreen(
                  patientId: widget.patientId,
                  documentsShared: relationship.scopes.contains(
                    Scope.documents,
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
