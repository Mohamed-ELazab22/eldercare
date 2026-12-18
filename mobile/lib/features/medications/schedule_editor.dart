import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

import '../../core/theme/app_colors.dart';
import '../../core/time/time_zones.dart';
import '../../l10n/app_localizations.dart';
import '../profile/profile_models.dart';
import '../profile/profile_repository.dart';
import '../records/record_widgets.dart' show formatDate;
import 'medication_widgets.dart';
import 'medications_models.dart';
import 'next_occurrences.dart';

/// The patient's profile time zone, or null while it loads or for a
/// doctor's own profile. Medication times follow it (M4 decision 4).
final profileTimezoneProvider = Provider.autoDispose<String?>((ref) {
  final profile = ref.watch(myProfileProvider).value;
  return profile is PatientProfile ? profile.timezone : null;
});

/// Today's date in [zone] (the phone's date if [zone] is null).
DateTime todayIn(String? zone, DateTime now) {
  final local = zone == null ? now.toLocal() : inZone(now, zone);
  return DateTime(local.year, local.month, local.day);
}

/// The same checks as the server (SRS 6.5), so mistakes are shown before
/// saving. Returns null when the schedule is valid. [today] is in the
/// patient's zone; [checkEndNotPast] is false when an unchanged schedule is
/// kept (the server only checks a new or changed one).
String? scheduleError(
  AppLocalizations l10n,
  Schedule schedule,
  DateTime today, {
  bool checkEndNotPast = true,
}) {
  if (schedule.kind == ScheduleKind.fixedTimes && schedule.times.isEmpty) {
    return l10n.errorNoTimes;
  }
  if (schedule.daysOfWeek.isEmpty) return l10n.errorNoDays;
  final end = schedule.endDate;
  if (end != null && end.isBefore(schedule.startDate)) {
    return l10n.errorEndBeforeStart;
  }
  if (checkEndNotPast && end != null && end.isBefore(today)) {
    return l10n.errorEndDateInPast;
  }
  return null;
}

/// Edits a schedule: set times (up to 6) or as needed, weekdays, start date
/// and optional end date, with a "Next reminders" preview.
///
/// The parent keeps the [schedule] and gets every change in [onChanged].
/// [zone] is the patient's profile time zone, used for the preview; with
/// [zone] null (a doctor's form) the preview is not shown, because the
/// doctor's phone may be in another zone than the patient.
class ScheduleEditor extends StatelessWidget {
  const ScheduleEditor({
    super.key,
    required this.schedule,
    required this.onChanged,
    required this.today,
    this.zone,
    this.errorText,
    this.now,
  });

  final Schedule schedule;
  final ValueChanged<Schedule> onChanged;
  final DateTime today;
  final String? zone;
  final String? errorText;

  /// The moment the preview starts from (tests pass a fixed time).
  final DateTime? now;

  Schedule _copy({
    ScheduleKind? kind,
    List<String>? times,
    List<int>? days,
    DateTime? start,
    DateTime? end,
    bool clearEnd = false,
  }) => Schedule(
    kind: kind ?? schedule.kind,
    times: times ?? schedule.times,
    daysOfWeek: days ?? schedule.daysOfWeek,
    startDate: start ?? schedule.startDate,
    endDate: clearEnd ? null : (end ?? schedule.endDate),
  );

  Future<void> _addTime(BuildContext context) async {
    final picked = await showTimePicker(
      context: context,
      initialTime: const TimeOfDay(hour: 8, minute: 0),
      initialEntryMode: TimePickerEntryMode.input,
    );
    if (picked == null) return;
    final text =
        '${picked.hour.toString().padLeft(2, '0')}:'
        '${picked.minute.toString().padLeft(2, '0')}';
    if (schedule.times.contains(text)) return; // each time once
    onChanged(_copy(times: [...schedule.times, text]..sort()));
  }

  Future<void> _pickDate(BuildContext context, {required bool end}) async {
    final first = end
        ? (schedule.startDate.isAfter(today) ? schedule.startDate : today)
        : today.subtract(const Duration(days: 365));
    final current = end ? schedule.endDate : schedule.startDate;
    final picked = await showDatePicker(
      context: context,
      initialDate: current != null && !current.isBefore(first)
          ? current
          : first,
      firstDate: first,
      lastDate: today.add(const Duration(days: 3650)),
      initialEntryMode: DatePickerEntryMode.calendarOnly,
    );
    if (picked == null) return;
    onChanged(end ? _copy(end: picked) : _copy(start: picked));
  }

  /// Weekdays in the order the app language uses (Saturday or Sunday first
  /// in Arabic, Sunday in US English), as ISO numbers 1 (Mon) to 7 (Sun).
  List<int> _weekdayOrder(BuildContext context) {
    // firstDayOfWeekIndex: 0 = Sunday ... 6 = Saturday.
    final first = MaterialLocalizations.of(context).firstDayOfWeekIndex;
    return [for (var i = 0; i < 7; i++) ((first + i + 6) % 7) + 1];
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final textTheme = Theme.of(context).textTheme;
    final fixed = schedule.kind == ScheduleKind.fixedTimes;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        SegmentedButton<ScheduleKind>(
          key: const Key('schedule-kind'),
          segments: [
            ButtonSegment(
              value: ScheduleKind.fixedTimes,
              icon: const Icon(Icons.schedule),
              label: Text(l10n.scheduleKindFixed),
            ),
            ButtonSegment(
              value: ScheduleKind.asNeeded,
              icon: const Icon(Icons.back_hand_outlined),
              label: Text(l10n.scheduleKindAsNeeded),
            ),
          ],
          selected: {schedule.kind},
          onSelectionChanged: (s) => onChanged(_copy(kind: s.single)),
        ),
        const SizedBox(height: 16),
        if (!fixed)
          IconLine(icon: Icons.info_outline, text: l10n.asNeededExplanation),
        if (fixed) ...[
          Text(l10n.scheduleTimesLabel, style: textTheme.titleMedium),
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              for (final time in schedule.times)
                InputChip(
                  key: Key('time-$time'),
                  label: Text(
                    formatScheduleTime(context, time),
                    style: const TextStyle(fontSize: 18),
                  ),
                  deleteButtonTooltipMessage: l10n.removeTime(
                    formatScheduleTime(context, time),
                  ),
                  onDeleted: () => onChanged(
                    _copy(times: [...schedule.times]..remove(time)),
                  ),
                ),
            ],
          ),
          const SizedBox(height: 8),
          Align(
            alignment: AlignmentDirectional.centerStart,
            child: OutlinedButton.icon(
              key: const Key('add-time'),
              onPressed: schedule.times.length >= maxScheduleTimes
                  ? null
                  : () => _addTime(context),
              icon: const Icon(Icons.add_alarm),
              label: Text(l10n.addTime),
            ),
          ),
          const SizedBox(height: 16),
          Text(l10n.scheduleDaysLabel, style: textTheme.titleMedium),
          SwitchListTile(
            key: const Key('every-day'),
            contentPadding: EdgeInsets.zero,
            title: Text(l10n.scheduleEveryDay),
            value: schedule.everyDay,
            onChanged: (on) => onChanged(_copy(days: on ? allWeekdays : [])),
          ),
          if (!schedule.everyDay)
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                for (final day in _weekdayOrder(context))
                  FilterChip(
                    key: Key('day-$day'),
                    label: Text(weekdayName(context, day)),
                    selected: schedule.daysOfWeek.contains(day),
                    onSelected: (on) => onChanged(
                      _copy(
                        days: on
                            ? ([...schedule.daysOfWeek, day]..sort())
                            : ([...schedule.daysOfWeek]..remove(day)),
                      ),
                    ),
                  ),
              ],
            ),
          const SizedBox(height: 16),
        ],
        Text(l10n.startDateLabel, style: textTheme.titleMedium),
        const SizedBox(height: 8),
        SizedBox(
          height: 48,
          child: OutlinedButton.icon(
            key: const Key('start-date'),
            onPressed: () => _pickDate(context, end: false),
            icon: const Icon(Icons.calendar_today_outlined),
            label: Text(formatDate(context, schedule.startDate)),
          ),
        ),
        const SizedBox(height: 16),
        Text(l10n.endDateLabel, style: textTheme.titleMedium),
        const SizedBox(height: 8),
        Row(
          children: [
            Expanded(
              child: SizedBox(
                height: 48,
                child: OutlinedButton.icon(
                  key: const Key('end-date'),
                  onPressed: () => _pickDate(context, end: true),
                  icon: const Icon(Icons.event_outlined),
                  label: Text(
                    schedule.endDate == null
                        ? l10n.noEndDate
                        : formatDate(context, schedule.endDate!),
                  ),
                ),
              ),
            ),
            if (schedule.endDate != null)
              IconButton(
                key: const Key('clear-end-date'),
                tooltip: l10n.clearValue,
                onPressed: () => onChanged(_copy(clearEnd: true)),
                icon: const Icon(Icons.clear),
              ),
          ],
        ),
        if (errorText != null) ...[
          const SizedBox(height: 8),
          IconLine(
            key: const Key('schedule-error'),
            icon: Icons.error_outline,
            color: AppColors.statusError,
            text: errorText!,
          ),
        ],
        if (fixed && zone != null) ...[
          const SizedBox(height: 16),
          _Preview(schedule: schedule, zone: zone!, now: now),
        ],
      ],
    );
  }
}

/// "Next reminders": the next three dose times of the schedule as it is
/// now in the form, in the profile time zone.
class _Preview extends StatelessWidget {
  const _Preview({required this.schedule, required this.zone, this.now});

  final Schedule schedule;
  final String zone;
  final DateTime? now;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final locale = Localizations.localeOf(context).toLanguageTag();
    final next = nextOccurrences(
      schedule,
      locationFor(zone),
      now ?? DateTime.now(),
    );
    return Card(
      key: const Key('next-reminders'),
      color: AppColors.softSage,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              l10n.nextRemindersLabel,
              style: Theme.of(context).textTheme.titleMedium,
            ),
            if (next.isEmpty)
              IconLine(
                icon: Icons.info_outline,
                text: l10n.noUpcomingReminders,
              ),
            for (final at in next)
              IconLine(
                icon: Icons.alarm,
                text:
                    '${DateFormat.MMMEd(locale).format(at)} · '
                    '${DateFormat.jm(locale).format(at)}',
              ),
            const SizedBox(height: 4),
            Text(
              l10n.timesInProfileZone(zone),
              style: Theme.of(context).textTheme.bodySmall,
            ),
          ],
        ),
      ),
    );
  }
}
