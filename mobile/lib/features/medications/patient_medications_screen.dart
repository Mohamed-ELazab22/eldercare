import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/text/bidi.dart';
import '../../core/theme/app_colors.dart';
import '../../core/time/clock.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../records/record_widgets.dart'
    show RecordFormState, optionalText, requiredText;
import '../safety/medicine_search_screen.dart';
import '../safety/safety_check_screen.dart';
import '../safety/safety_models.dart';
import '../safety/safety_widgets.dart';
import 'adherence_view.dart';
import 'medication_widgets.dart';
import 'medications_models.dart';
import 'medications_repository.dart';
import 'schedule_editor.dart';

/// A doctor's view of one patient's medications (FR-027, FR-028, FR-030,
/// FR-036). Opened from the patient screen only when the patient shares the
/// `medications` scope; the backend checks every request again.
///
/// - Doctor medications from every doctor, with the prescriber's name;
///   stopped ones are marked. Edit and Stop only on the doctor's own
///   (BR-016).
/// - The patient's shared personal reminders, labelled "patient-reported,
///   unverified".
/// - The 7 or 30-day adherence summary.
class PatientMedicationsScreen extends ConsumerWidget {
  const PatientMedicationsScreen({
    super.key,
    required this.patientId,
    required this.doctorId,
  });

  final String patientId;

  /// The signed-in doctor.
  final String doctorId;

  Future<void> _openForm(
    BuildContext context,
    WidgetRef ref, [
    DoctorMedication? medication,
  ]) async {
    final saved = await Navigator.of(context).push<bool>(
      MaterialPageRoute(
        builder: (_) =>
            DoctorMedicationForm(patientId: patientId, medication: medication),
      ),
    );
    if (saved == true) _reload(ref);
  }

  void _reload(WidgetRef ref) {
    ref.invalidate(medicationsProvider(patientId));
    ref.invalidate(adherenceProvider);
  }

  Future<void> _stop(
    BuildContext context,
    WidgetRef ref,
    DoctorMedication medication,
  ) async {
    final stopped = await showDialog<bool>(
      context: context,
      builder: (_) => _StopDialog(patientId: patientId, medication: medication),
    );
    if (stopped == true) _reload(ref);
  }

  /// Links a free-text medication to a product, once (M5 decision 9): choose
  /// the product, then the same Safety Check panel. "Modify" or going back
  /// from the panel returns to the search.
  Future<void> _link(
    BuildContext context,
    WidgetRef ref,
    DoctorMedication medication,
  ) async {
    final repository = ref.read(medicationsRepositoryProvider);
    var query = medication.enteredName;
    while (context.mounted) {
      final choice = await Navigator.of(context).push<MedicineChoice>(
        MaterialPageRoute(
          builder: (_) => MedicineSearchScreen(
            initialQuery: query,
            offerAiSuggestions: true,
          ),
        ),
      );
      if (choice is! CatalogChoice || !context.mounted) return;
      final outcome = await Navigator.of(context).push<SafetyOutcome>(
        MaterialPageRoute(
          builder: (_) => SafetyCheckScreen(
            patientId: patientId,
            medicine: choice,
            linkMedicationId: medication.id,
            onProceed: (check) => repository.linkProduct(
              patientId,
              medication.id,
              productId: choice.item.id,
              checkId: check.id,
            ),
          ),
        ),
      );
      if (outcome == SafetyOutcome.cancelled || !context.mounted) return;
      if (outcome == SafetyOutcome.saved) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(AppLocalizations.of(context).medicationLinked),
          ),
        );
        _reload(ref);
        return;
      }
      query = choice.item.displayName;
    }
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final medications = ref.watch(medicationsProvider(patientId));
    final reminders = ref.watch(sharedRemindersProvider(patientId));

    return Scaffold(
      appBar: AppBar(title: Text(l10n.sectionMedications)),
      floatingActionButton: FloatingActionButton.extended(
        key: const Key('add-medication'),
        onPressed: () => _openForm(context, ref),
        icon: const Icon(Icons.add),
        label: Text(l10n.addMedication),
      ),
      body: SafeArea(
        child: RefreshIndicator(
          onRefresh: () async {
            _reload(ref);
            ref.invalidate(sharedRemindersProvider(patientId));
          },
          child: ListView(
            padding: const EdgeInsets.all(16),
            children: [
              MedicationSectionHeader(
                key: const Key('doctor-meds-section'),
                icon: prescribedIcon,
                title: l10n.doctorMedsSectionTitle,
                hint: l10n.doctorMedsSectionHint,
              ),
              ...switch (medications) {
                AsyncData(:final value) when value.isEmpty => [
                  EmptyState(
                    icon: prescribedIcon,
                    message: l10n.noDoctorMedications,
                  ),
                ],
                AsyncData(:final value) => [
                  for (final medication in value)
                    MedicationCard(
                      key: Key('medication-${medication.id}'),
                      medication: medication,
                      forDoctor: true,
                      trailing: medication.canChange(doctorId)
                          ? _OwnMedicationButtons(
                              medication: medication,
                              onEdit: () => _openForm(context, ref, medication),
                              onStop: () => _stop(context, ref, medication),
                              onLink: medication.canLink(doctorId)
                                  ? () => _link(context, ref, medication)
                                  : null,
                            )
                          : null,
                    ),
                ],
                AsyncError(:final error) => [
                  SectionError(
                    key: const Key('medications-error'),
                    message: errorMessage(l10n, error),
                    onRetry: () =>
                        ref.invalidate(medicationsProvider(patientId)),
                  ),
                ],
                _ => [const _Loading()],
              },
              const SizedBox(height: 16),
              const Divider(thickness: 2),
              const SizedBox(height: 8),
              MedicationSectionHeader(
                key: const Key('shared-reminders-section'),
                icon: reminderIcon,
                title: l10n.sharedRemindersTitle,
                hint: l10n.sharedRemindersHint,
              ),
              ...switch (reminders) {
                AsyncData(:final value) when value.isEmpty => [
                  EmptyState(
                    icon: reminderIcon,
                    message: l10n.noSharedReminders,
                  ),
                ],
                AsyncData(:final value) => [
                  for (final reminder in value)
                    ReminderCard(
                      key: Key('shared-reminder-${reminder.id}'),
                      reminder: reminder,
                      forDoctor: true,
                    ),
                ],
                AsyncError(:final error) => [
                  SectionError(
                    key: const Key('shared-reminders-error'),
                    message: errorMessage(l10n, error),
                    onRetry: () =>
                        ref.invalidate(sharedRemindersProvider(patientId)),
                  ),
                ],
                _ => [const _Loading()],
              },
              const SizedBox(height: 16),
              const Divider(thickness: 2),
              const SizedBox(height: 8),
              Semantics(
                header: true,
                child: Text(
                  l10n.adherenceTitle,
                  key: const Key('doctor-adherence-section'),
                  style: Theme.of(context).textTheme.titleLarge,
                ),
              ),
              const SizedBox(height: 8),
              AdherenceView(patientId: patientId, forDoctor: true),
              const SizedBox(height: 80),
            ],
          ),
        ),
      ),
    );
  }
}

class _Loading extends StatelessWidget {
  const _Loading();

  @override
  Widget build(BuildContext context) => const Padding(
    padding: EdgeInsets.all(24),
    child: Center(child: CircularProgressIndicator()),
  );
}

/// Edit and Stop, shown only on the signed-in doctor's own active
/// medications.
class _OwnMedicationButtons extends StatelessWidget {
  const _OwnMedicationButtons({
    required this.medication,
    required this.onEdit,
    required this.onStop,
    this.onLink,
  });

  final DoctorMedication medication;
  final VoidCallback onEdit;
  final VoidCallback onStop;

  /// Set only for a free-text medication, which can be linked once.
  final VoidCallback? onLink;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Padding(
      padding: const EdgeInsets.only(top: 8),
      child: Wrap(
        spacing: 8,
        runSpacing: 8,
        children: [
          if (onLink != null) ...[
            IconLine(icon: Icons.info_outline, text: l10n.linkToMedicineHint),
            OutlinedButton.icon(
              key: Key('link-medication-${medication.id}'),
              onPressed: onLink,
              icon: const Icon(Icons.link),
              label: Text(l10n.linkToMedicine),
            ),
          ],
          OutlinedButton.icon(
            key: Key('edit-medication-${medication.id}'),
            onPressed: onEdit,
            icon: const Icon(Icons.edit_outlined),
            label: Text(l10n.edit),
          ),
          OutlinedButton.icon(
            key: Key('stop-medication-${medication.id}'),
            style: OutlinedButton.styleFrom(
              foregroundColor: AppColors.statusError,
            ),
            onPressed: onStop,
            icon: const Icon(Icons.block),
            label: Text(l10n.stopMedication),
          ),
        ],
      ),
    );
  }
}

/// Asks before stopping, with an optional reason. Pops true when stopped.
class _StopDialog extends ConsumerStatefulWidget {
  const _StopDialog({required this.patientId, required this.medication});

  final String patientId;
  final DoctorMedication medication;

  @override
  ConsumerState<_StopDialog> createState() => _StopDialogState();
}

class _StopDialogState extends ConsumerState<_StopDialog> {
  final _reason = TextEditingController();
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _reason.dispose();
    super.dispose();
  }

  Future<void> _stop() async {
    final l10n = AppLocalizations.of(context);
    final reason = _reason.text.trim();
    if (reason.length > 200) {
      setState(() => _error = l10n.validationMaxLength(200));
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await ref
          .read(medicationsRepositoryProvider)
          .stopMedication(
            widget.patientId,
            widget.medication.id,
            reason: reason.isEmpty ? null : reason,
          );
      if (!mounted) return;
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(l10n.medicationStoppedDone)));
      Navigator.of(context).pop(true);
    } catch (e) {
      if (mounted) setState(() => _error = errorMessage(l10n, e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return AlertDialog(
      title: Text(l10n.stopMedicationTitle),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            UserText(
              widget.medication.enteredName,
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const SizedBox(height: 8),
            Text(l10n.stopMedicationText),
            const SizedBox(height: 16),
            TextField(
              key: const Key('stop-reason'),
              controller: _reason,
              decoration: InputDecoration(labelText: l10n.fieldStopReason),
            ),
            if (_error != null) ...[
              const SizedBox(height: 8),
              ErrorMessage(_error!),
            ],
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: _busy ? null : () => Navigator.of(context).pop(false),
          child: Text(l10n.cancel),
        ),
        TextButton(
          key: const Key('confirm-stop-medication'),
          onPressed: _busy ? null : _stop,
          child: Text(l10n.stopMedication),
        ),
      ],
    );
  }
}

/// Adds a medication for the patient, or edits the doctor's own one.
///
/// A new medication: choose the medicine, fill in the form, then the Safety
/// Check panel runs the check and saves when the doctor proceeds (FR-039).
/// "Modify" there comes back to this form with everything still filled in.
///
/// The medicine cannot be changed afterwards (a different medicine is a new
/// prescription), so an edit needs no check. A schedule change applies from
/// now on.
class DoctorMedicationForm extends ConsumerStatefulWidget {
  const DoctorMedicationForm({
    super.key,
    required this.patientId,
    this.medication,
  });

  final String patientId;

  /// null: add a new medication.
  final DoctorMedication? medication;

  @override
  ConsumerState<DoctorMedicationForm> createState() =>
      _DoctorMedicationFormState();
}

class _DoctorMedicationFormState extends ConsumerState<DoctorMedicationForm>
    with RecordFormState<DoctorMedicationForm> {
  late final _dosage = TextEditingController(text: widget.medication?.dosage);
  late final _instructions = TextEditingController(
    text: widget.medication?.instructions,
  );
  MedicineChoice? _medicine;
  Schedule? _schedule;
  bool _triedToSave = false;

  /// The doctor's phone may be in another zone than the patient, so "today"
  /// here is only a first check; the server checks again in the patient's
  /// zone.
  DateTime get _today => todayIn(null, ref.read(clockProvider)());

  AutovalidateMode get _fieldValidation =>
      _triedToSave ? AutovalidateMode.always : AutovalidateMode.disabled;

  @override
  void dispose() {
    _dosage.dispose();
    _instructions.dispose();
    super.dispose();
  }

  bool get _scheduleChanged {
    final original = widget.medication?.schedule;
    return original == null ||
        jsonEncode(original.toJson()) != jsonEncode(_schedule!.toJson());
  }

  String? _scheduleProblem(AppLocalizations l10n) => scheduleError(
    l10n,
    _schedule!,
    _today,
    checkEndNotPast: _scheduleChanged,
  );

  @override
  bool validateExtra() {
    final l10n = AppLocalizations.of(context);
    // The form checks only the fields near the screen (a list drops the
    // others), so the texts are checked here too: no check is run for a
    // medication the server would refuse.
    final ok =
        _scheduleProblem(l10n) == null &&
        requiredText(l10n, _dosage.text, 200) == null &&
        optionalText(l10n, _instructions.text, 1000) == null &&
        (widget.medication != null || _medicine != null);
    setState(() {
      _triedToSave = true;
      error = ok ? null : l10n.errorValidation;
    });
    return ok;
  }

  /// The changed fields of an edit, or everything for a new medication
  /// (the safety check id is added when it is saved).
  Map<String, dynamic> _body() {
    final dosage = _dosage.text.trim();
    final instructions = _instructions.text.trim().isEmpty
        ? null
        : _instructions.text.trim();
    final original = widget.medication;
    if (original == null) {
      return {
        ...switch (_medicine!) {
          CatalogChoice(:final item) => {'catalog_product_id': item.id},
          FreeTextChoice(:final name) => {'entered_name': name},
          final ConfirmedIngredientsChoice choice => {
            'entered_name': choice.name,
            'ingredient_ids': choice.ingredientIds,
          },
        },
        'dosage': dosage,
        'instructions': instructions,
        'schedule': _schedule!.toJson(),
      };
    }
    return {
      if (dosage != original.dosage) 'dosage': dosage,
      if (instructions != original.instructions) 'instructions': instructions,
      if (_scheduleChanged) 'schedule': _schedule!.toJson(),
    };
  }

  void _saveEdit() => save(() async {
    final body = _body();
    if (body.isEmpty) return;
    await ref
        .read(medicationsRepositoryProvider)
        .editMedication(widget.patientId, widget.medication!.id, body);
  });

  Future<void> _chooseMedicine() async {
    final choice = await Navigator.of(context).push<MedicineChoice>(
      MaterialPageRoute(
        builder: (_) => MedicineSearchScreen(
          initialQuery: switch (_medicine) {
            CatalogChoice(:final item) => item.displayName,
            FreeTextChoice(:final name) => name,
            ConfirmedIngredientsChoice(:final name) => name,
            null => '',
          },
          allowFreeText: true,
          offerAiSuggestions: true,
        ),
      ),
    );
    if (choice != null && mounted) setState(() => _medicine = choice);
  }

  Future<void> _checkAndSave() async {
    final fieldsOk = form.currentState!.validate();
    if (!validateExtra() || !fieldsOk) return;
    final body = _body();
    final outcome = await Navigator.of(context).push<SafetyOutcome>(
      MaterialPageRoute(
        builder: (_) => SafetyCheckScreen(
          patientId: widget.patientId,
          medicine: _medicine!,
          onProceed: (check) =>
              ref.read(medicationsRepositoryProvider).addMedication(
                widget.patientId,
                {...body, 'safety_check_id': check.id},
              ),
        ),
      ),
    );
    if (!mounted) return;
    switch (outcome) {
      case SafetyOutcome.saved:
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(AppLocalizations.of(context).saved)),
        );
        Navigator.of(context).pop(true);
      case SafetyOutcome.cancelled:
        Navigator.of(context).pop(false);
      case SafetyOutcome.modified || null:
        break; // stay on the form
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final original = widget.medication;
    _schedule ??=
        original?.schedule ??
        Schedule(kind: ScheduleKind.fixedTimes, startDate: _today);

    return Scaffold(
      appBar: AppBar(
        title: Text(
          original == null ? l10n.addMedication : l10n.editMedication,
        ),
      ),
      body: SafeArea(
        child: Form(
          key: form,
          child: ListView(
            padding: const EdgeInsets.all(24),
            children: [
              if (original == null) ...[
                _MedicineField(
                  medicine: _medicine,
                  onChoose: _chooseMedicine,
                  showError: _triedToSave && _medicine == null,
                ),
              ] else ...[
                UserText(
                  original.enteredName,
                  key: const Key('medication-name-fixed'),
                  style: Theme.of(context).textTheme.titleLarge,
                ),
                IconLine(icon: Icons.info_outline, text: l10n.nameCannotChange),
              ],
              const SizedBox(height: 16),
              TextFormField(
                key: const Key('medication-dosage'),
                controller: _dosage,
                autovalidateMode: _fieldValidation,
                decoration: InputDecoration(labelText: l10n.fieldDosage),
                validator: (v) => requiredText(l10n, v, 200),
              ),
              const SizedBox(height: 16),
              TextFormField(
                key: const Key('medication-instructions'),
                controller: _instructions,
                autovalidateMode: _fieldValidation,
                minLines: 1,
                maxLines: 4,
                decoration: InputDecoration(labelText: l10n.fieldInstructions),
                validator: (v) => optionalText(l10n, v, 1000),
              ),
              const SizedBox(height: 24),
              IconLine(icon: Icons.public, text: l10n.scheduleInPatientZone),
              const SizedBox(height: 8),
              ScheduleEditor(
                schedule: _schedule!,
                today: _today,
                errorText: _triedToSave ? _scheduleProblem(l10n) : null,
                onChanged: (s) => setState(() => _schedule = s),
              ),
              if (original != null)
                ...saveButton(l10n, _saveEdit)
              else ...[
                const SizedBox(height: 24),
                if (error != null) ...[
                  ErrorMessage(error!),
                  const SizedBox(height: 16),
                ],
                IconLine(
                  icon: Icons.info_outline,
                  text: l10n.safetyCheckBeforeSaving,
                ),
                const SizedBox(height: 12),
                SubmitButton(
                  key: const Key('run-safety-check'),
                  label: l10n.runSafetyCheck,
                  onPressed: _checkAndSave,
                  height: 56,
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}

/// The medicine of a new medication: a button to choose it, or the confirmed
/// product or free text with "Change".
class _MedicineField extends StatelessWidget {
  const _MedicineField({
    required this.medicine,
    required this.onChoose,
    required this.showError,
  });

  final MedicineChoice? medicine;
  final VoidCallback onChoose;
  final bool showError;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final medicine = this.medicine;
    if (medicine == null) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          ConstrainedBox(
            constraints: const BoxConstraints(minHeight: 56),
            child: OutlinedButton.icon(
              key: const Key('choose-medicine'),
              onPressed: onChoose,
              icon: const Icon(Icons.search),
              label: Text(l10n.chooseMedicineTitle),
            ),
          ),
          if (showError) ...[
            const SizedBox(height: 8),
            ErrorMessage(l10n.errorChooseMedicine),
          ],
        ],
      );
    }
    return Card(
      key: const Key('chosen-medicine'),
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            switch (medicine) {
              CatalogChoice(:final item) => ProductSummary(item: item),
              FreeTextChoice(:final name) => UserText(
                name,
                style: Theme.of(context).textTheme.titleMedium,
              ),
              ConfirmedIngredientsChoice(:final name) => UserText(
                name,
                style: Theme.of(context).textTheme.titleMedium,
              ),
            },
            if (medicine is ConfirmedIngredientsChoice)
              IconLine(
                key: const Key('confirmed-ingredients'),
                icon: Icons.fact_check_outlined,
                bold: true,
                text: l10n.confirmedIngredientsLabel(
                  ingredientList(medicine.ingredientNames),
                ),
              ),
            if (medicine is FreeTextChoice)
              IconLine(
                icon: Icons.warning_amber_outlined,
                color: AppColors.statusWarning,
                bold: true,
                text: l10n.freeTextLabel,
              ),
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: TextButton.icon(
                key: const Key('change-medicine'),
                onPressed: onChoose,
                icon: const Icon(Icons.edit_outlined),
                label: Text(l10n.changeMedicine),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
