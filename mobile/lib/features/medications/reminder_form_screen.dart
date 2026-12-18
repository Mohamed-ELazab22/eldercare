import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/theme/app_colors.dart';
import '../../core/time/clock.dart';
import '../../l10n/app_localizations.dart';
import '../records/record_widgets.dart'
    show RecordFormState, optionalText, requiredText;
import 'medication_widgets.dart';
import 'medications_models.dart';
import 'medications_repository.dart';
import 'schedule_editor.dart';

/// Adds or edits one of the patient's personal reminders (FR-029, FR-030).
///
/// The screen says plainly that a reminder is not a prescription (BR-006).
/// Saving pops `true`; the caller reloads the list (and, from step 5, the
/// phone's reminders).
class ReminderFormScreen extends ConsumerStatefulWidget {
  const ReminderFormScreen({super.key, this.reminder});

  /// null: add a new reminder.
  final PersonalReminder? reminder;

  @override
  ConsumerState<ReminderFormScreen> createState() => _ReminderFormState();
}

class _ReminderFormState extends ConsumerState<ReminderFormScreen>
    with RecordFormState<ReminderFormScreen> {
  late final _name = TextEditingController(
    text: widget.reminder?.medicationName,
  );
  late final _note = TextEditingController(text: widget.reminder?.dosageNote);
  late bool _shared = widget.reminder?.sharedWithDoctors ?? false;
  Schedule? _schedule; // set on first build, once "today" is known
  bool _triedToSave = false;
  bool _deleting = false;

  DateTime get _now => ref.read(clockProvider)();

  /// After the first save attempt, the text fields check themselves whenever
  /// they are built, so an error is still shown after scrolling away and back
  /// (a list rebuilds fields that leave the screen).
  AutovalidateMode get _fieldValidation =>
      _triedToSave ? AutovalidateMode.always : AutovalidateMode.disabled;

  @override
  void dispose() {
    _name.dispose();
    _note.dispose();
    super.dispose();
  }

  bool get _scheduleChanged {
    final original = widget.reminder?.schedule;
    if (original == null) return true;
    return jsonEncode(original.toJson()) != jsonEncode(_schedule!.toJson());
  }

  String? _scheduleProblem(AppLocalizations l10n, DateTime today) =>
      scheduleError(l10n, _schedule!, today, checkEndNotPast: _scheduleChanged);

  @override
  bool validateExtra() {
    final l10n = AppLocalizations.of(context);
    final today = todayIn(ref.read(profileTimezoneProvider), _now);
    setState(() => _triedToSave = true);
    return _scheduleProblem(l10n, today) == null;
  }

  /// A new reminder sends everything. An edit sends only what changed, so an
  /// unchanged schedule never starts a new schedule version.
  Map<String, dynamic> _body() {
    final name = _name.text.trim();
    final note = _note.text.trim().isEmpty ? null : _note.text.trim();
    final original = widget.reminder;
    if (original == null) {
      return {
        'medication_name': name,
        'dosage_note': note,
        'schedule': _schedule!.toJson(),
        'shared_with_doctors': _shared,
      };
    }
    return {
      if (name != original.medicationName) 'medication_name': name,
      if (note != original.dosageNote) 'dosage_note': note,
      if (_scheduleChanged) 'schedule': _schedule!.toJson(),
      if (_shared != original.sharedWithDoctors) 'shared_with_doctors': _shared,
    };
  }

  void _save() => save(() async {
    final repository = ref.read(medicationsRepositoryProvider);
    final original = widget.reminder;
    if (original == null) {
      await repository.addReminder(_body());
    } else {
      final body = _body();
      if (body.isNotEmpty) await repository.editReminder(original.id, body);
    }
  });

  Future<void> _delete() async {
    final l10n = AppLocalizations.of(context);
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        content: Text(l10n.deleteReminderConfirm),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context).pop(false),
            child: Text(l10n.cancel),
          ),
          TextButton(
            key: const Key('confirm-delete-reminder'),
            onPressed: () => Navigator.of(context).pop(true),
            child: Text(l10n.delete),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
    setState(() {
      _deleting = true;
      error = null;
    });
    try {
      await ref
          .read(medicationsRepositoryProvider)
          .deleteReminder(widget.reminder!.id);
      if (!mounted) return;
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(l10n.reminderDeleted)));
      Navigator.of(context).pop(true);
    } catch (e) {
      if (mounted) setState(() => error = errorMessage(l10n, e));
    } finally {
      if (mounted) setState(() => _deleting = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final zone = ref.watch(profileTimezoneProvider);
    final today = todayIn(zone, _now);
    _schedule ??=
        widget.reminder?.schedule ??
        Schedule(kind: ScheduleKind.fixedTimes, startDate: today);

    return Scaffold(
      appBar: AppBar(
        title: Text(
          widget.reminder == null
              ? l10n.addReminderTitle
              : l10n.editReminderTitle,
        ),
      ),
      body: SafeArea(
        child: Form(
          key: form,
          child: ListView(
            padding: const EdgeInsets.all(24),
            children: [
              Card(
                color: AppColors.warmSand,
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: IconLine(
                    key: const Key('not-prescription-notice'),
                    icon: reminderIcon,
                    bold: true,
                    text: l10n.reminderNotPrescriptionNotice,
                  ),
                ),
              ),
              const SizedBox(height: 16),
              TextFormField(
                key: const Key('reminder-name'),
                autovalidateMode: _fieldValidation,
                controller: _name,
                decoration: InputDecoration(
                  labelText: l10n.fieldMedicationName,
                ),
                validator: (v) => requiredText(l10n, v, 200),
              ),
              const SizedBox(height: 16),
              TextFormField(
                key: const Key('reminder-note'),
                autovalidateMode: _fieldValidation,
                controller: _note,
                decoration: InputDecoration(labelText: l10n.fieldDosageNote),
                validator: (v) => optionalText(l10n, v, 200),
              ),
              const SizedBox(height: 24),
              ScheduleEditor(
                schedule: _schedule!,
                today: today,
                zone: zone,
                now: _now,
                errorText: _triedToSave
                    ? _scheduleProblem(l10n, today)
                    : null,
                onChanged: (s) => setState(() => _schedule = s),
              ),
              const SizedBox(height: 16),
              SwitchListTile(
                key: const Key('share-with-doctors'),
                contentPadding: EdgeInsets.zero,
                title: Text(l10n.shareWithDoctorsLabel),
                subtitle: Text(l10n.shareWithDoctorsHint),
                value: _shared,
                onChanged: (on) => setState(() => _shared = on),
              ),
              ...saveButton(l10n, _save),
              if (widget.reminder != null) ...[
                const SizedBox(height: 16),
                SizedBox(
                  height: 48,
                  child: OutlinedButton.icon(
                    key: const Key('delete-reminder'),
                    style: OutlinedButton.styleFrom(
                      foregroundColor: AppColors.statusError,
                    ),
                    onPressed: _deleting || saving ? null : _delete,
                    icon: _deleting
                        ? const SizedBox.square(
                            dimension: 20,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.delete_outline),
                    label: Text(l10n.deleteReminder),
                  ),
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}

/// Opens the reminder form; returns true if something was saved or deleted.
Future<bool> openReminderForm(
  BuildContext context, {
  PersonalReminder? reminder,
}) async {
  final changed = await Navigator.of(context).push<bool>(
    MaterialPageRoute(builder: (_) => ReminderFormScreen(reminder: reminder)),
  );
  return changed == true;
}
