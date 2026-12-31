import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/theme/app_colors.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../auth/auth_controller.dart';
import '../care/care_models.dart';
import 'documents_screen.dart';
import 'entries_screens.dart';
import 'record_widgets.dart';
import 'vitals_screen.dart';

/// One section of the medical record and the consent scope that covers it.
enum RecordSection {
  history(Scope.medicalRecords, Icons.history_edu_outlined),
  diagnoses(Scope.medicalRecords, Icons.assignment_outlined),
  allergies(Scope.medicalRecords, Icons.warning_amber_outlined),
  vitals(Scope.medicalRecords, Icons.monitor_heart_outlined),
  documents(Scope.documents, Icons.folder_outlined);

  const RecordSection(this.scope, this.icon);
  final Scope scope;
  final IconData icon;

  String label(AppLocalizations l10n) => switch (this) {
    history => l10n.sectionHistory,
    diagnoses => l10n.sectionDiagnoses,
    allergies => l10n.sectionAllergies,
    vitals => l10n.sectionVitals,
    documents => l10n.sectionDocuments,
  };
}

/// The list of record sections for one patient.
///
/// A doctor sees every section, but a section whose scope the patient has not
/// shared shows "Not shared by the patient" and cannot be opened, so its data
/// is never requested. The backend refuses such requests anyway.
class RecordsOverview extends StatelessWidget {
  const RecordsOverview({
    super.key,
    required this.patientId,
    required this.viewer,
    required this.shared,
  });

  final String patientId;
  final RecordsViewer viewer;

  /// Scopes the viewer may read. The patient has all of them.
  final Set<Scope> shared;

  Widget _screenFor(RecordSection section) => switch (section) {
    RecordSection.history => HistoryScreen(
      patientId: patientId,
      viewer: viewer,
    ),
    RecordSection.diagnoses => DiagnosesScreen(
      patientId: patientId,
      viewer: viewer,
    ),
    RecordSection.allergies => AllergiesScreen(
      patientId: patientId,
      viewer: viewer,
    ),
    RecordSection.vitals => VitalsScreen(patientId: patientId, viewer: viewer),
    RecordSection.documents => DocumentsScreen(
      patientId: patientId,
      viewer: viewer,
    ),
  };

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final section in RecordSection.values)
          SectionTile(
            key: Key('section-${section.name}'),
            icon: section.icon,
            label: section.label(l10n),
            shared: shared.contains(section.scope),
            onOpen: () => Navigator.of(context).push(
              MaterialPageRoute<void>(builder: (_) => _screenFor(section)),
            ),
          ),
      ],
    );
  }
}

/// One section a viewer can open, or a locked "Not shared by the patient"
/// tile when [shared] is false. Also used for the medications section (M4).
class SectionTile extends StatelessWidget {
  const SectionTile({
    super.key,
    required this.icon,
    required this.label,
    required this.shared,
    required this.onOpen,
  });

  final IconData icon;
  final String label;
  final bool shared;
  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    return Card(
      margin: const EdgeInsets.only(bottom: AppSpace.cardGap),
      child: ListTile(
        minTileHeight: 64,
        contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
        leading: Icon(
          shared ? icon : Icons.lock_outline,
          color: AppColors.primary,
          size: 28,
        ),
        title: Text(label, style: const TextStyle(fontSize: 18)),
        subtitle: shared ? null : const NotSharedNotice(),
        trailing: shared ? const Icon(Icons.chevron_right) : null,
        enabled: shared,
        onTap: shared ? onOpen : null,
      ),
    );
  }
}

/// The patient's own records ("My records").
class MyRecordsScreen extends ConsumerWidget {
  const MyRecordsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final auth = ref.watch(authControllerProvider);
    if (auth is! SignedIn) return const SizedBox.shrink();
    final user = auth.user;
    return Scaffold(
      appBar: AppBar(title: AppBarTitle(l10n.myRecordsTitle)),
      body: SafeArea(
        child: ListView(
          padding: AppSpace.screen,
          children: [
            RecordsOverview(
              patientId: user.id,
              viewer: RecordsViewer(userId: user.id, role: user.role),
              shared: Scope.values.toSet(),
            ),
          ],
        ),
      ),
    );
  }
}
