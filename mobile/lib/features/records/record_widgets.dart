import '../profile/patient_gender.dart';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/auth/session.dart';
import '../../core/text/bidi.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import 'records_models.dart';

/// Who is looking at the records, and what the app offers them.
///
/// These checks only decide which buttons to show. The backend checks every
/// request again (role, relationship, consent scope, ownership).
class RecordsViewer {
  const RecordsViewer({required this.userId, required this.role});

  final String userId;
  final UserRole role;

  bool get isPatient => role == UserRole.patient;
  bool get isDoctor => role == UserRole.doctor;

  /// History and vital signs: the patient or a doctor with access.
  bool get canAddHistory => isPatient || isDoctor;
  bool get canAddVital => isPatient || isDoctor;

  /// Diagnoses and allergies: only a doctor.
  bool get canAddDiagnosis => isDoctor;
  bool get canAddAllergy => isDoctor;

  /// Only the person who recorded an entry may edit it (BR-013).
  bool canEdit(RecordEntry entry) => entry.recordedBy(userId);

  /// BR-014: the patient may delete vitals they recorded.
  bool canDeleteVital(VitalSign vital) => isPatient && vital.recordedBy(userId);

  /// Documents: the patient or a doctor with the documents scope.
  bool get canUploadDocument => isPatient || isDoctor;

  /// BR-014: whoever uploaded a document may delete it.
  bool canDeleteDocument(MedicalDocument document) =>
      document.recordedBy(userId);
}

/// "12 Dec 2026" in the app language.
String formatDate(BuildContext context, DateTime date) =>
    DateFormat.yMMMd(Localizations.localeOf(context).toLanguageTag())
        .format(date);

/// Who recorded an entry, so patient-entered and doctor-entered content are
/// never confused (BR-011): an icon and a sentence, never colour alone.
class RecorderLabel extends StatelessWidget {
  const RecorderLabel({super.key, required this.entry, required this.viewer});

  final RecordEntry entry;
  final RecordsViewer viewer;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final recorder = entry.recorder;
    final (icon, text) = entry.recordedBy(viewer.userId)
        ? (Icons.person_outline, l10n.recordedByYou)
        : switch (recorder.role) {
            UserRole.patient => (Icons.person_outline, l10n.recordedByPatient),
            _ => (
              Icons.medical_services_outlined,
              l10n.recordedByDoctor(isolatedPart(recorder.fullName)),
            ),
          };
    return Row(
      children: [
        Icon(icon, size: 18, color: AppColors.primary),
        const SizedBox(width: 8),
        Expanded(
          child: Text(text, style: Theme.of(context).textTheme.bodyMedium),
        ),
      ],
    );
  }
}

/// A list screen body for one kind of record: loading, error with retry,
/// empty, or the items. Pull down to reload.
class RecordList<T> extends StatelessWidget {
  const RecordList({
    super.key,
    required this.value,
    required this.onReload,
    required this.emptyIcon,
    required this.emptyMessage,
    required this.itemBuilder,
    this.header,
  });

  final AsyncValue<List<T>> value;
  final Future<void> Function() onReload;
  final IconData emptyIcon;
  final String emptyMessage;
  final Widget Function(BuildContext context, T item) itemBuilder;

  /// Shown above the list (for example, who may add entries).
  final Widget? header;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return value.when(
      loading: () => const LoadingView(),
      error: (e, _) =>
          ErrorView(message: errorMessage(l10n, e), onRetry: onReload),
      data: (items) => RefreshIndicator(
        onRefresh: onReload,
        child: ListView(
          padding: AppSpace.screenAboveFab,
          children: [
            ?header,
            if (items.isEmpty)
              EmptyState(icon: emptyIcon, message: emptyMessage)
            else
              for (final item in items) itemBuilder(context, item),
          ],
        ),
      ),
    );
  }
}

/// One record as a card: a title line, details, who recorded it, and an
/// edit button when the viewer may edit it.
class RecordCard extends StatelessWidget {
  const RecordCard({
    super.key,
    required this.title,
    required this.entry,
    required this.viewer,
    this.subtitle,
    this.details = const [],
    this.onEdit,
    this.trailing,
  });

  final String title;
  final String? subtitle;
  final List<String> details;
  final RecordEntry entry;
  final RecordsViewer viewer;
  final VoidCallback? onEdit;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final text = Theme.of(context).textTheme;
    return Card(
      key: Key('record-${entry.id}'),
      margin: const EdgeInsets.only(bottom: AppSpace.cardGap),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 12, 8, 12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(title, style: text.titleMedium),
                      if (subtitle != null) ...[
                        const SizedBox(height: 4),
                        Text(subtitle!, style: text.bodyLarge),
                      ],
                    ],
                  ),
                ),
                ?trailing,
                if (onEdit != null)
                  IconButton(
                    key: Key('edit-${entry.id}'),
                    tooltip: l10n.edit,
                    onPressed: onEdit,
                    icon: const Icon(Icons.edit_outlined),
                  ),
              ],
            ),
            for (final line in details) ...[
              const SizedBox(height: 4),
              Text(line, style: text.bodyLarge),
            ],
            const SizedBox(height: 8),
            RecorderLabel(entry: entry, viewer: viewer),
          ],
        ),
      ),
    );
  }
}

/// A large "add" button at the bottom of a list screen (56 dp).
class AddRecordButton extends StatelessWidget {
  const AddRecordButton({
    super.key,
    required this.label,
    required this.onPressed,
  });

  final String label;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    return ConstrainedBox(
      constraints: const BoxConstraints(minHeight: 56),
      child: FloatingActionButton.extended(
        key: const Key('add-record'),
        onPressed: onPressed,
        icon: const Icon(Icons.add),
        label: Text(label, style: const TextStyle(fontSize: 18)),
      ),
    );
  }
}

/// A date chosen with the date picker; past dates only (the server refuses
/// future dates). [onChanged] null value clears an optional date.
class DateField extends StatelessWidget {
  const DateField({
    super.key,
    required this.label,
    required this.value,
    required this.onChanged,
    required this.pickKey,
    this.optional = false,
    this.errorText,
  });

  /// Key of the button that opens the picker (for tests).
  final String pickKey;
  final String label;
  final DateTime? value;
  final ValueChanged<DateTime?> onChanged;
  final bool optional;
  final String? errorText;

  Future<void> _pick(BuildContext context) async {
    final now = DateTime.now();
    final picked = await showDatePicker(
      context: context,
      initialDate: value ?? now,
      firstDate: DateTime(1900),
      lastDate: now,
      initialEntryMode: DatePickerEntryMode.input,
    );
    if (picked != null) onChanged(picked);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(label, style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 8),
        Row(
          children: [
            Expanded(
              child: SizedBox(
                height: 48,
                child: OutlinedButton.icon(
                  key: Key(pickKey),
                  onPressed: () => _pick(context),
                  icon: const Icon(Icons.calendar_today_outlined),
                  label: Text(
                    value == null
                        ? l10n.chooseDate
                        : formatDate(context, value!),
                  ),
                ),
              ),
            ),
            if (optional && value != null)
              IconButton(
                tooltip: l10n.clearValue,
                onPressed: () => onChanged(null),
                icon: const Icon(Icons.clear),
              ),
          ],
        ),
        if (errorText != null) ...[
          const SizedBox(height: 4),
          Text(errorText!, style: const TextStyle(color: AppColors.alert)),
        ],
      ],
    );
  }
}

/// Shared save logic for record forms: validates, shows the submitting
/// state, shows a translated error, and closes the form on success.
mixin RecordFormState<T extends ConsumerStatefulWidget> on ConsumerState<T> {
  final form = GlobalKey<FormState>();
  bool saving = false;
  String? error;

  /// Extra checks that are not text fields (for example a required date).
  bool validateExtra() => true;

  Future<void> save(Future<void> Function() call) async {
    final fieldsOk = form.currentState!.validate();
    if (!validateExtra() || !fieldsOk) return;
    final l10n = AppLocalizations.of(context);
    setState(() {
      saving = true;
      error = null;
    });
    try {
      await call();
      if (!mounted) return;
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(l10n.saved)));
      Navigator.of(context).pop(true);
    } catch (e) {
      if (mounted) setState(() => error = errorMessage(l10n, e));
    } finally {
      if (mounted) setState(() => saving = false);
    }
  }

  List<Widget> saveButton(AppLocalizations l10n, VoidCallback onSave) => [
    const SizedBox(height: 24),
    if (error != null) ...[ErrorMessage(error!), const SizedBox(height: 16)],
    SubmitButton(
      key: const Key('save-record'),
      label: saveLabel(context),
      busy: saving,
      onPressed: onSave,
      height: 56,
    ),
  ];
}

/// A required text field limited to [max] characters (the server's limit).
String? requiredText(AppLocalizations l10n, String? value, int max) {
  final text = (value ?? '').trim();
  if (text.isEmpty) return l10n.validationRequired;
  if (text.length > max) return l10n.validationMaxLength(max);
  return null;
}

/// An optional text field limited to [max] characters.
String? optionalText(AppLocalizations l10n, String? value, int max) =>
    (value ?? '').trim().length > max ? l10n.validationMaxLength(max) : null;

/// "Not shared by the patient": a section the doctor may not open.
class NotSharedNotice extends StatelessWidget {
  const NotSharedNotice({super.key});

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        const Icon(Icons.lock_outline, size: 18, color: AppColors.text),
        const SizedBox(width: 8),
        Flexible(child: Text(AppLocalizations.of(context).notSharedByPatient)),
      ],
    );
  }
}
