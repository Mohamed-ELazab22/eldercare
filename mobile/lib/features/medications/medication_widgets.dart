import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

import '../../core/text/bidi.dart';
import '../../core/theme/app_colors.dart';
import '../../l10n/app_localizations.dart';
import '../records/record_widgets.dart' show formatDate;
import '../safety/safety_widgets.dart' show ingredientList, productTitle;
import 'medications_models.dart';

/// A medicine's name for the patient. In Arabic, a medicine linked to a
/// catalog product shows the product's Arabic name, with the English name
/// underneath in smaller text; otherwise (English, or free text with no
/// catalog link) the name as it was entered.
class MedicineName extends StatelessWidget {
  const MedicineName(this.name, {super.key, this.arabicName, this.style});

  final String name;
  final String? arabicName;
  final TextStyle? style;

  @override
  Widget build(BuildContext context) {
    final arabic = Localizations.localeOf(context).languageCode == 'ar';
    final ar = arabicName;
    if (!arabic || ar == null || ar.trim().isEmpty || ar == name) {
      return UserText(name, style: style);
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        UserText(ar, style: style),
        UserText(name, style: Theme.of(context).textTheme.bodySmall),
      ],
    );
  }
}

/// A count such as "24", written with the same digits as the times on screen.
/// Flutter's Arabic date symbols use Arabic-Indic digits (٢٤) while intl's
/// Arabic number format uses Western ones, so the digits are taken from the
/// date symbols: a count next to "٦:٢١ م" then reads "٢٤", not "24".
String formatCount(BuildContext context, int value) {
  final zero = DateFormat.d(Localizations.localeOf(context).toLanguageTag())
      .dateSymbols
      .ZERODIGIT;
  final text = '$value';
  if (zero == null || zero == '0') return text;
  final shift = zero.codeUnitAt(0) - 0x30;
  return String.fromCharCodes(
    text.codeUnits.map((c) => c >= 0x30 && c <= 0x39 ? c + shift : c),
  );
}

/// "8:00 AM" (or the Arabic form) for a schedule time "HH:MM".
String formatScheduleTime(BuildContext context, String hhmm) {
  final [hour, minute] = hhmm.split(':').map(int.parse).toList();
  return DateFormat.jm(Localizations.localeOf(context).toLanguageTag())
      .format(DateTime(2000, 1, 1, hour, minute));
}

/// The short weekday name, for ISO weekday 1 (Monday) to 7 (Sunday).
String weekdayName(BuildContext context, int isoWeekday) =>
    // 1 January 2024 was a Monday.
    DateFormat.E(Localizations.localeOf(context).toLanguageTag())
        .format(DateTime(2024, 1, isoWeekday));

/// Times, days and dates of a schedule as two short lines, for example
/// "8:00 AM · 8:00 PM" and "Every day · From 1 Dec 2026".
(String, String) scheduleLines(BuildContext context, Schedule schedule) {
  final l10n = AppLocalizations.of(context);
  final times = schedule.kind == ScheduleKind.asNeeded
      ? l10n.scheduleAsNeeded
      : schedule.times.map((t) => formatScheduleTime(context, t)).join(' · ');
  final days = schedule.everyDay
      ? l10n.scheduleEveryDay
      : schedule.daysOfWeek
            .map((d) => weekdayName(context, d))
            .join(
              Localizations.localeOf(context).languageCode == 'ar'
                  ? '، '
                  : ', ',
            );
  final start = formatDate(context, schedule.startDate);
  final dates = schedule.endDate == null
      ? l10n.scheduleFrom(start)
      : l10n.scheduleFromTo(start, formatDate(context, schedule.endDate!));
  final daysAndDates = schedule.kind == ScheduleKind.asNeeded
      ? dates
      : '$days · $dates';
  return (times, daysAndDates);
}

/// An icon and a sentence (never colour alone).
class IconLine extends StatelessWidget {
  const IconLine({
    super.key,
    required this.icon,
    required this.text,
    this.color = AppColors.darkText,
    this.bold = false,
    this.typed = false,
  });

  final IconData icon;
  final String text;

  /// True when [text] was typed by a person (a dosage or a note), so it is
  /// laid out in its own direction. See [UserText].
  final bool typed;
  final Color color;
  final bool bold;

  TextStyle get _style =>
      TextStyle(color: color, fontWeight: bold ? FontWeight.w600 : null);

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(top: 4),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(icon, size: 20, color: color),
          const SizedBox(width: 8),
          Expanded(
            child: typed
                ? UserText(text, style: _style)
                : Text(text, style: _style),
          ),
        ],
      ),
    );
  }
}

/// The schedule of a medication or reminder, as two icon lines.
class ScheduleText extends StatelessWidget {
  const ScheduleText({super.key, required this.schedule});
  final Schedule schedule;

  @override
  Widget build(BuildContext context) {
    final (times, days) = scheduleLines(context, schedule);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        IconLine(icon: Icons.schedule, text: times),
        IconLine(icon: Icons.calendar_today_outlined, text: days),
      ],
    );
  }
}

/// Icons that keep doctor medications and personal reminders apart
/// everywhere in the app (BR-006).
const prescribedIcon = Icons.medical_services_outlined;
const reminderIcon = Icons.alarm;

/// The heading of one of the two medication sections: an icon, a title and a
/// one-line explanation.
class MedicationSectionHeader extends StatelessWidget {
  const MedicationSectionHeader({
    super.key,
    required this.icon,
    required this.title,
    required this.hint,
  });

  final IconData icon;
  final String title;
  final String hint;

  @override
  Widget build(BuildContext context) {
    final textTheme = Theme.of(context).textTheme;
    return Semantics(
      header: true,
      child: Padding(
        padding: const EdgeInsets.only(top: 8, bottom: 8),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(icon, size: 32, color: AppColors.forestGreen),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(title, style: textTheme.titleLarge),
                  Text(hint, style: textTheme.bodyMedium),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// A doctor medication: name, dosage, instructions, schedule, prescriber,
/// and whether it is stopped or completed. [trailing] holds the doctor's
/// buttons, if any.
class MedicationCard extends StatelessWidget {
  const MedicationCard({
    super.key,
    required this.medication,
    this.forDoctor = false,
    this.trailing,
  });

  final DoctorMedication medication;

  /// Doctors also see that a medication is free text (safety checks cannot
  /// compare it).
  final bool forDoctor;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final textTheme = Theme.of(context).textTheme;
    final ended = medication.state != MedicationState.active;
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      color: ended ? AppColors.warmSand : null,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                const Icon(prescribedIcon, color: AppColors.forestGreen),
                const SizedBox(width: 8),
                Expanded(
                  child: MedicineName(
                    medication.enteredName,
                    arabicName: medication.product?.brandNameAr,
                    style: textTheme.titleMedium,
                  ),
                ),
              ],
            ),
            if (medication.product case final product?) ...[
              IconLine(
                icon: Icons.link,
                text: l10n.linkedToMedicine(productTitle(context, product)),
              ),
              IconLine(
                icon: Icons.science_outlined,
                text: l10n.activeIngredients(
                  ingredientList(product.ingredients),
                ),
              ),
            ] else if (forDoctor)
              IconLine(
                icon: Icons.link_off,
                color: AppColors.statusWarning,
                text: l10n.freeTextLabel,
              ),
            if (medication.state == MedicationState.stopped)
              IconLine(
                icon: Icons.block,
                bold: true,
                text: medication.stoppedAt == null
                    ? l10n.medicationStopped
                    : l10n.medicationStoppedOn(
                        formatDate(context, medication.stoppedAt!.toLocal()),
                      ),
              ),
            if (medication.state == MedicationState.completed)
              IconLine(
                icon: Icons.check_circle_outline,
                bold: true,
                text: l10n.medicationCompleted,
              ),
            if (medication.stoppedReason != null)
              IconLine(
                icon: Icons.notes,
                text: l10n.stopReasonLabel(
                  isolatedPart(medication.stoppedReason!),
                ),
              ),
            IconLine(
              icon: Icons.medication_outlined,
              text: medication.dosage,
              typed: true,
            ),
            if (medication.instructions != null)
              IconLine(
                icon: Icons.info_outline,
                text: medication.instructions!,
                typed: true,
              ),
            ScheduleText(schedule: medication.schedule),
            IconLine(
              icon: Icons.person_outline,
              text: l10n.prescribedBy(medication.prescriber.fullName),
            ),
            ?trailing,
          ],
        ),
      ),
    );
  }
}

/// A personal reminder. [forDoctor] adds the "patient-reported, unverified"
/// label; the patient sees whether it is shared instead.
class ReminderCard extends StatelessWidget {
  const ReminderCard({
    super.key,
    required this.reminder,
    this.forDoctor = false,
    this.onTap,
  });

  final PersonalReminder reminder;
  final bool forDoctor;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final textTheme = Theme.of(context).textTheme;
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                children: [
                  const Icon(reminderIcon, color: AppColors.forestGreen),
                  const SizedBox(width: 8),
                  Expanded(
                    child: MedicineName(
                      reminder.medicationName,
                      arabicName: reminder.product?.brandNameAr,
                      style: textTheme.titleMedium,
                    ),
                  ),
                  if (onTap != null) const Icon(Icons.chevron_right),
                ],
              ),
              if (forDoctor)
                IconLine(
                  icon: Icons.report_outlined,
                  bold: true,
                  color: AppColors.statusWarning,
                  text: l10n.patientReportedUnverified,
                ),
              if (reminder.product case final product?)
                IconLine(
                  icon: Icons.link,
                  text: l10n.linkedToMedicine(productTitle(context, product)),
                ),
              if (reminder.dosageNote != null)
                IconLine(
                  icon: Icons.medication_outlined,
                  text: reminder.dosageNote!,
                  typed: true,
                ),
              ScheduleText(schedule: reminder.schedule),
              if (!forDoctor)
                IconLine(
                  icon: reminder.sharedWithDoctors
                      ? Icons.visibility_outlined
                      : Icons.lock_outline,
                  text: reminder.sharedWithDoctors
                      ? l10n.sharedWithDoctors
                      : l10n.notSharedWithDoctors,
                ),
            ],
          ),
        ),
      ),
    );
  }
}

/// An error inside one section, with its own retry button, so one failed
/// list does not hide the other.
class SectionError extends StatelessWidget {
  const SectionError({super.key, required this.message, required this.onRetry});
  final String message;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            IconLine(
              icon: Icons.cloud_off,
              color: AppColors.statusError,
              text: message,
            ),
            const SizedBox(height: 8),
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: OutlinedButton.icon(
                onPressed: onRetry,
                icon: const Icon(Icons.refresh),
                label: Text(AppLocalizations.of(context).retry),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
