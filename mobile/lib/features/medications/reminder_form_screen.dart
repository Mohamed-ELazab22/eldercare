import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/time/clock.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../records/record_widgets.dart'
    show RecordFormState, optionalText, requiredText;
import '../safety/medicine_search_screen.dart';
import '../safety/safety_models.dart';
import '../safety/safety_widgets.dart';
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

  /// The optional catalog link. It only matters to doctors' safety checks,
  /// and only while the reminder is shared (M5 decision 10).
  late CatalogItem? _product = widget.reminder?.product;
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
        'catalog_product_id': ?_product?.id,
        'dosage_note': note,
        'schedule': _schedule!.toJson(),
        'shared_with_doctors': _shared,
      };
    }
    return {
      if (name != original.medicationName) 'medication_name': name,
      // null removes the link.
      if (_product?.id != original.product?.id)
        'catalog_product_id': _product?.id,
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

  /// The search starts with the name already typed. An empty name is filled
  /// in from the chosen medicine; a typed name is never replaced.
  Future<void> _chooseProduct() async {
    final choice = await Navigator.of(context).push<MedicineChoice>(
      MaterialPageRoute(
        builder: (_) => MedicineSearchScreen(initialQuery: _name.text.trim()),
      ),
    );
    if (choice is! CatalogChoice || !mounted) return;
    final item = choice.item;
    final arabic = Localizations.localeOf(context).languageCode == 'ar';
    setState(() {
      _product = item;
      if (_name.text.trim().isEmpty) {
        _name.text = arabic
            ? item.brandNameAr ?? item.displayName
            : item.displayName;
      }
    });
  }

  /// An existing link was kept although the name was changed.
  bool get _linkMayBeWrong {
    final original = widget.reminder;
    return original?.product != null &&
        _product?.id == original!.product!.id &&
        _name.text.trim() != original.medicationName;
  }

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
        title: AppBarTitle(
          widget.reminder == null
              ? l10n.addReminderTitle
              : l10n.editReminderTitle,
        ),
      ),
      body: SafeArea(
        child: Form(
          key: form,
          child: ListView(
            padding: AppSpace.screen,
            children: [
              Card(
                color: AppColors.soft,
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
              // Follows the name, for the "check the link" line.
              ListenableBuilder(
                listenable: _name,
                builder: (_, _) => _ProductLink(
                  product: _product,
                  mayBeWrong: _linkMayBeWrong,
                  onChoose: _chooseProduct,
                  onRemove: () => setState(() => _product = null),
                ),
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
                errorText: _triedToSave ? _scheduleProblem(l10n, today) : null,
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
                      foregroundColor: AppColors.alert,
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

/// "Link to a medicine from the list (optional)".
class _ProductLink extends StatelessWidget {
  const _ProductLink({
    required this.product,
    required this.mayBeWrong,
    required this.onChoose,
    required this.onRemove,
  });

  final CatalogItem? product;
  final bool mayBeWrong;
  final VoidCallback onChoose;
  final VoidCallback onRemove;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final product = this.product;
    return Card(
      key: const Key('reminder-link'),
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              l10n.reminderLinkTitle,
              style: Theme.of(context).textTheme.titleMedium,
            ),
            IconLine(icon: Icons.info_outline, text: l10n.reminderLinkHint),
            const SizedBox(height: 12),
            if (product != null) ...[
              ProductSummary(item: product),
              if (mayBeWrong)
                IconLine(
                  key: const Key('link-may-be-wrong'),
                  icon: Icons.warning_amber_outlined,
                  color: AppColors.warning,
                  bold: true,
                  text: l10n.reminderLinkCheckName,
                ),
              const SizedBox(height: 12),
            ],
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                OutlinedButton.icon(
                  key: const Key('choose-link'),
                  onPressed: onChoose,
                  icon: const Icon(Icons.search),
                  label: Text(
                    product == null ? l10n.chooseFromList : l10n.changeMedicine,
                  ),
                ),
                if (product != null)
                  TextButton.icon(
                    key: const Key('remove-link'),
                    onPressed: onRemove,
                    icon: const Icon(Icons.link_off),
                    label: Text(l10n.removeLink),
                  ),
              ],
            ),
          ],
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
