import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show ProviderOrFamily;
import 'package:material_ui/material_ui.dart';

import '../../l10n/app_localizations.dart';
import 'record_widgets.dart';
import 'records_models.dart';
import 'records_repository.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/widgets/common.dart';

/// Opens [form] as a full screen; reloads [provider] if something was saved.
Future<void> _openForm(
  BuildContext context,
  WidgetRef ref,
  Widget form,
  ProviderOrFamily provider,
) async {
  final saved = await Navigator.of(context)
      .push<bool>(MaterialPageRoute(builder: (_) => form));
  if (saved == true) ref.invalidate(provider);
}

// --- medical history (FR-019) ---------------------------------------------------

String historyCategoryLabel(AppLocalizations l10n, HistoryCategory c) =>
    switch (c) {
      HistoryCategory.chronicCondition => l10n.historyChronic,
      HistoryCategory.previousCondition => l10n.historyPrevious,
      HistoryCategory.surgery => l10n.historySurgery,
    };

class HistoryScreen extends ConsumerWidget {
  const HistoryScreen({
    super.key,
    required this.patientId,
    required this.viewer,
  });

  final String patientId;
  final RecordsViewer viewer;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final provider = historyProvider(patientId);
    void open([HistoryEntry? entry]) => _openForm(
      context,
      ref,
      HistoryForm(patientId: patientId, entry: entry),
      provider,
    );
    return Scaffold(
      appBar: AppBar(title: AppBarTitle(l10n.sectionHistory)),
      floatingActionButton: viewer.canAddHistory
          ? AddRecordButton(label: l10n.addHistory, onPressed: open)
          : null,
      body: SafeArea(
        child: RecordList<HistoryEntry>(
          value: ref.watch(provider),
          onReload: () => ref.refresh(provider.future),
          emptyIcon: Icons.history_edu_outlined,
          emptyMessage: l10n.historyEmpty,
          itemBuilder: (context, e) => RecordCard(
            entry: e,
            viewer: viewer,
            title: historyCategoryLabel(l10n, e.category),
            subtitle: e.description,
            details: [
              if (e.onsetDate != null)
                l10n.historySince(formatDate(context, e.onsetDate!)),
            ],
            onEdit: viewer.canEdit(e) ? () => open(e) : null,
          ),
        ),
      ),
    );
  }
}

class HistoryForm extends ConsumerStatefulWidget {
  const HistoryForm({super.key, required this.patientId, this.entry});
  final String patientId;

  /// null: add a new entry.
  final HistoryEntry? entry;

  @override
  ConsumerState<HistoryForm> createState() => _HistoryFormState();
}

class _HistoryFormState extends ConsumerState<HistoryForm>
    with RecordFormState<HistoryForm> {
  late HistoryCategory _category =
      widget.entry?.category ?? HistoryCategory.chronicCondition;
  late final _description = TextEditingController(
    text: widget.entry?.description,
  );
  late DateTime? _onset = widget.entry?.onsetDate;

  @override
  void dispose() {
    _description.dispose();
    super.dispose();
  }

  void _save() => save(
    () => ref.read(recordsRepositoryProvider).saveHistory(widget.patientId, {
      'category': _category.apiName,
      'description': _description.text.trim(),
      'onset_date': _onset == null ? null : formatApiDate(_onset!),
    }, entryId: widget.entry?.id),
  );

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Scaffold(
      appBar: AppBar(
        title: AppBarTitle(widget.entry == null ? l10n.addHistory : l10n.edit),
      ),
      body: SafeArea(
        child: Form(
          key: form,
          child: ListView(
            padding: AppSpace.screen,
            children: [
              Text(
                l10n.fieldHistoryType,
                style: Theme.of(context).textTheme.titleMedium,
              ),
              RadioGroup<HistoryCategory>(
                groupValue: _category,
                onChanged: (v) => setState(() => _category = v!),
                child: Column(
                  children: [
                    for (final c in HistoryCategory.values)
                      RadioListTile<HistoryCategory>(
                        key: Key('category-${c.apiName}'),
                        value: c,
                        title: Text(historyCategoryLabel(l10n, c)),
                      ),
                  ],
                ),
              ),
              const SizedBox(height: 16),
              TextFormField(
                key: const Key('history-description'),
                controller: _description,
                minLines: 2,
                maxLines: 5,
                decoration: InputDecoration(labelText: l10n.fieldDescription),
                validator: (v) => requiredText(l10n, v, 1000),
              ),
              const SizedBox(height: 24),
              DateField(
                pickKey: 'onset-date',
                label: l10n.fieldOnsetDate,
                value: _onset,
                optional: true,
                onChanged: (d) => setState(() => _onset = d),
              ),
              ...saveButton(l10n, _save),
            ],
          ),
        ),
      ),
    );
  }
}

// --- diagnoses (FR-020) ---------------------------------------------------------

class DiagnosesScreen extends ConsumerWidget {
  const DiagnosesScreen({
    super.key,
    required this.patientId,
    required this.viewer,
  });

  final String patientId;
  final RecordsViewer viewer;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final provider = diagnosesProvider(patientId);
    void open([Diagnosis? entry]) => _openForm(
      context,
      ref,
      DiagnosisForm(patientId: patientId, entry: entry),
      provider,
    );
    return Scaffold(
      appBar: AppBar(title: AppBarTitle(l10n.sectionDiagnoses)),
      floatingActionButton: viewer.canAddDiagnosis
          ? AddRecordButton(label: l10n.addDiagnosis, onPressed: open)
          : null,
      body: SafeArea(
        child: RecordList<Diagnosis>(
          value: ref.watch(provider),
          onReload: () => ref.refresh(provider.future),
          emptyIcon: Icons.assignment_outlined,
          emptyMessage: viewer.isPatient
              ? l10n.diagnosesEmptyPatient
              : l10n.diagnosesEmpty,
          itemBuilder: (context, d) => RecordCard(
            entry: d,
            viewer: viewer,
            title: d.title,
            details: [
              l10n.diagnosedOn(formatDate(context, d.diagnosedOn)),
              ?d.notes,
            ],
            onEdit: viewer.canEdit(d) ? () => open(d) : null,
          ),
        ),
      ),
    );
  }
}

class DiagnosisForm extends ConsumerStatefulWidget {
  const DiagnosisForm({super.key, required this.patientId, this.entry});
  final String patientId;
  final Diagnosis? entry;

  @override
  ConsumerState<DiagnosisForm> createState() => _DiagnosisFormState();
}

class _DiagnosisFormState extends ConsumerState<DiagnosisForm>
    with RecordFormState<DiagnosisForm> {
  late final _title = TextEditingController(text: widget.entry?.title);
  late final _notes = TextEditingController(text: widget.entry?.notes);
  late DateTime? _date = widget.entry?.diagnosedOn;
  bool _dateMissing = false;

  @override
  void dispose() {
    _title.dispose();
    _notes.dispose();
    super.dispose();
  }

  @override
  bool validateExtra() {
    setState(() => _dateMissing = _date == null);
    return !_dateMissing;
  }

  void _save() => save(() {
    final notes = _notes.text.trim();
    return ref.read(recordsRepositoryProvider).saveDiagnosis(widget.patientId, {
      'title': _title.text.trim(),
      'diagnosed_on': formatApiDate(_date!),
      'notes': notes.isEmpty ? null : notes,
    }, entryId: widget.entry?.id);
  });

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Scaffold(
      appBar: AppBar(
        title: AppBarTitle(widget.entry == null ? l10n.addDiagnosis : l10n.edit),
      ),
      body: SafeArea(
        child: Form(
          key: form,
          child: ListView(
            padding: AppSpace.screen,
            children: [
              TextFormField(
                key: const Key('diagnosis-title'),
                controller: _title,
                decoration: InputDecoration(labelText: l10n.fieldDiagnosis),
                validator: (v) => requiredText(l10n, v, 200),
              ),
              const SizedBox(height: 24),
              DateField(
                pickKey: 'diagnosed-on',
                label: l10n.fieldDiagnosedOn,
                value: _date,
                errorText: _dateMissing ? l10n.validationRequired : null,
                onChanged: (d) => setState(() {
                  _date = d;
                  _dateMissing = false;
                }),
              ),
              const SizedBox(height: 24),
              TextFormField(
                key: const Key('diagnosis-notes'),
                controller: _notes,
                minLines: 2,
                maxLines: 6,
                decoration: InputDecoration(labelText: l10n.fieldNotes),
                validator: (v) => optionalText(l10n, v, 2000),
              ),
              ...saveButton(l10n, _save),
            ],
          ),
        ),
      ),
    );
  }
}

// --- allergies (FR-021) ---------------------------------------------------------

String severityLabel(AppLocalizations l10n, AllergySeverity s) => switch (s) {
  AllergySeverity.mild => l10n.severityMild,
  AllergySeverity.moderate => l10n.severityModerate,
  AllergySeverity.severe => l10n.severitySevere,
};

class AllergiesScreen extends ConsumerWidget {
  const AllergiesScreen({
    super.key,
    required this.patientId,
    required this.viewer,
  });

  final String patientId;
  final RecordsViewer viewer;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final provider = allergiesProvider(patientId);
    void open([Allergy? entry]) => _openForm(
      context,
      ref,
      AllergyForm(patientId: patientId, entry: entry),
      provider,
    );
    return Scaffold(
      appBar: AppBar(title: AppBarTitle(l10n.sectionAllergies)),
      floatingActionButton: viewer.canAddAllergy
          ? AddRecordButton(label: l10n.addAllergy, onPressed: open)
          : null,
      body: SafeArea(
        child: RecordList<Allergy>(
          value: ref.watch(provider),
          onReload: () => ref.refresh(provider.future),
          emptyIcon: Icons.warning_amber_outlined,
          emptyMessage: viewer.isPatient
              ? l10n.allergiesEmptyPatient
              : l10n.allergiesEmpty,
          itemBuilder: (context, a) => RecordCard(
            entry: a,
            viewer: viewer,
            title: a.allergen,
            details: [
              l10n.allergyReaction(a.reaction),
              l10n.allergySeverity(severityLabel(l10n, a.severity)),
            ],
            onEdit: viewer.canEdit(a) ? () => open(a) : null,
          ),
        ),
      ),
    );
  }
}

class AllergyForm extends ConsumerStatefulWidget {
  const AllergyForm({super.key, required this.patientId, this.entry});
  final String patientId;
  final Allergy? entry;

  @override
  ConsumerState<AllergyForm> createState() => _AllergyFormState();
}

class _AllergyFormState extends ConsumerState<AllergyForm>
    with RecordFormState<AllergyForm> {
  late final _allergen = TextEditingController(text: widget.entry?.allergen);
  late final _reaction = TextEditingController(text: widget.entry?.reaction);
  late AllergySeverity _severity =
      widget.entry?.severity ?? AllergySeverity.moderate;

  @override
  void dispose() {
    _allergen.dispose();
    _reaction.dispose();
    super.dispose();
  }

  void _save() => save(
    () => ref.read(recordsRepositoryProvider).saveAllergy(widget.patientId, {
      'allergen': _allergen.text.trim(),
      'reaction': _reaction.text.trim(),
      'severity': _severity.name,
    }, entryId: widget.entry?.id),
  );

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Scaffold(
      appBar: AppBar(
        title: AppBarTitle(widget.entry == null ? l10n.addAllergy : l10n.edit),
      ),
      body: SafeArea(
        child: Form(
          key: form,
          child: ListView(
            padding: AppSpace.screen,
            children: [
              TextFormField(
                key: const Key('allergen'),
                controller: _allergen,
                decoration: InputDecoration(labelText: l10n.fieldAllergen),
                validator: (v) => requiredText(l10n, v, 200),
              ),
              const SizedBox(height: 16),
              TextFormField(
                key: const Key('reaction'),
                controller: _reaction,
                minLines: 1,
                maxLines: 4,
                decoration: InputDecoration(labelText: l10n.fieldReaction),
                validator: (v) => requiredText(l10n, v, 500),
              ),
              const SizedBox(height: 24),
              Text(
                l10n.fieldSeverity,
                style: Theme.of(context).textTheme.titleMedium,
              ),
              RadioGroup<AllergySeverity>(
                groupValue: _severity,
                onChanged: (v) => setState(() => _severity = v!),
                child: Column(
                  children: [
                    for (final s in AllergySeverity.values)
                      RadioListTile<AllergySeverity>(
                        key: Key('severity-${s.name}'),
                        value: s,
                        title: Text(severityLabel(l10n, s)),
                      ),
                  ],
                ),
              ),
              ...saveButton(l10n, _save),
            ],
          ),
        ),
      ),
    );
  }
}
