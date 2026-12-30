import '../../core/api/error_messages.dart';
import '../../core/text/bidi.dart';
import '../../core/theme/app_colors.dart';

import '../../core/time/clock.dart';
import '../../core/time/time_zones.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../profile/patient_gender.dart';
import 'answer_controller.dart';
import 'medication_widgets.dart';
import 'medications_models.dart';
import 'notification_focus.dart';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

import 'reminder_sync.dart';
import 'today_provider.dart';

/// "8:00 AM" for an instant, in [zone].
String formatInstantTime(BuildContext context, DateTime instant, String zone) =>
    DateFormat.jm(Localizations.localeOf(context).toLanguageTag())
        .format(inZone(instant, zone));

/// The patient's doses for today on the Home screen (FR-032, FR-034), with
/// large Taken / Skipped buttons for every dose that can be answered now.
class TodaySection extends ConsumerWidget {
  const TodaySection({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final today = ref.watch(todayOccurrencesProvider);
    // Once the reloaded list arrives, saved answers come from the server.
    ref.listen(todayOccurrencesProvider, (_, next) {
      if (next is AsyncData) {
        ref.read(answerControllerProvider.notifier).forgetSaved();
      }
    });

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Semantics(
          header: true,
          child: Text(
            l10n.todayTitle,
            key: const Key('today-title'),
            style: Theme.of(context).textTheme.titleLarge,
          ),
        ),
        const SizedBox(height: 8),
        // Keeps showing the old list while it reloads. If a reload fails,
        // the error and "Try again" are shown above the old list, so the
        // patient knows it may be out of date.
        if (today case AsyncValue(:final error?, hasValue: true))
          _loadError(context, ref, error),
        ...switch (today) {
          AsyncValue(:final value?) when value.items.isEmpty => [
            EmptyState(
              icon: Icons.check_circle_outline,
              message: l10n.todayEmpty,
            ),
          ],
          AsyncValue(:final value?) => _groups(context, ref, value),
          AsyncError(:final error) => [_loadError(context, ref, error)],
          _ => [
            const Padding(
              padding: EdgeInsets.all(24),
              child: Center(child: CircularProgressIndicator()),
            ),
          ],
        },
      ],
    );
  }
}

/// The load error with "Try again".
Widget _loadError(BuildContext context, WidgetRef ref, Object error) {
  final l10n = AppLocalizations.of(context);
  return Card(
    key: const Key('today-error'),
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          ErrorMessage(errorMessage(l10n, error)),
          const SizedBox(height: 8),
          Align(
            alignment: AlignmentDirectional.centerStart,
            child: OutlinedButton.icon(
              key: const Key('today-retry'),
              onPressed: () => ref.invalidate(todayOccurrencesProvider),
              icon: const Icon(Icons.refresh),
              label: Text(l10n.retry),
            ),
          ),
        ],
      ),
    ),
  );
}

/// Now (doses to answer, highlighted), Overdue (late doses, in the warning
/// colour), Upcoming, then Done; an empty group is left out.
List<Widget> _groups(BuildContext context, WidgetRef ref, TodayList list) {
  final l10n = AppLocalizations.of(context);
  // Doses in the "Medication due now" card are not listed twice.
  final asked = ref.watch(askedNowProvider).map((o) => o.key).toSet();
  final groups = groupToday([
    for (final o in list.items)
      if (!asked.contains(o.key)) o,
  ], ref.watch(clockProvider)());
  List<Widget> group(
    String name,
    IconData icon,
    String title,
    List<Occurrence> items, {
    bool highlight = false,
    Color? color,
  }) => [
    if (items.isNotEmpty) ...[
      _GroupHeading(
        key: Key('today-group-$name'),
        icon: icon,
        title: title,
        highlight: highlight,
        color: color,
      ),
      for (final occurrence in items)
        OccurrenceTile(
          key: Key('occurrence-${occurrence.key}'),
          occurrence: occurrence,
          list: list,
          highlight: highlight,
        ),
    ],
  ];

  return [
    ...group(
      'now',
      Icons.notifications_active_outlined,
      l10n.todayGroupNow,
      groups.now,
      highlight: true,
    ),
    ...group(
      'overdue',
      Icons.warning_amber_rounded,
      l10n.todayGroupOverdue,
      groups.overdue,
      color: AppColors.statusWarning,
    ),
    ...group(
      'upcoming',
      Icons.schedule,
      l10n.todayGroupUpcoming,
      groups.upcoming,
    ),
    ...group(
      'done',
      Icons.check_circle_outline,
      l10n.todayGroupDone,
      groups.done,
    ),
  ];
}

/// The dose(s) the tapped notification was for, at the top of Home with the
/// usual buttons. Hidden when there is nothing to ask (see [askedNowProvider]).
class AskedNowCard extends ConsumerStatefulWidget {
  const AskedNowCard({super.key});

  @override
  ConsumerState<AskedNowCard> createState() => _AskedNowCardState();
}

class _AskedNowCardState extends ConsumerState<AskedNowCard> {
  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final asked = ref.watch(askedNowProvider);
    final list = ref.watch(todayOccurrencesProvider).value;
    // When a new card appears, scroll Home back to the top to show it.
    ref.listen(askedNowProvider, (previous, next) {
      if (next.isNotEmpty && (previous == null || previous.isEmpty)) {
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (mounted) Scrollable.ensureVisible(context);
        });
      }
    });
    if (asked.isEmpty || list == null) return const SizedBox.shrink();

    return Container(
      key: const Key('asked-now'),
      margin: const EdgeInsets.only(bottom: 16),
      padding: const EdgeInsets.fromLTRB(12, 4, 12, 0),
      decoration: BoxDecoration(
        color: AppColors.softSage,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: AppColors.forestGreen, width: 2),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              const Icon(
                Icons.notifications_active,
                color: AppColors.forestGreen,
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Semantics(
                  header: true,
                  child: Text(
                    l10n.askedNowTitle,
                    style: Theme.of(context).textTheme.titleLarge?.copyWith(
                      color: AppColors.forestGreen,
                      fontWeight: FontWeight.bold,
                    ),
                  ),
                ),
              ),
              IconButton(
                key: const Key('asked-now-close'),
                tooltip: l10n.close,
                onPressed: () => ref.read(focusedDoseProvider.notifier).clear(),
                icon: const Icon(Icons.close),
              ),
            ],
          ),
          for (final occurrence in asked)
            OccurrenceTile(
              key: Key('occurrence-${occurrence.key}'),
              occurrence: occurrence,
              list: list,
              highlight: true,
            ),
        ],
      ),
    );
  }
}

class _GroupHeading extends StatelessWidget {
  const _GroupHeading({
    super.key,
    required this.icon,
    required this.title,
    required this.highlight,
    this.color,
  });

  final IconData icon;
  final String title;
  final bool highlight;

  /// Overrides the heading colour (the warning colour for Overdue).
  final Color? color;

  @override
  Widget build(BuildContext context) {
    final color =
        this.color ?? (highlight ? AppColors.forestGreen : AppColors.darkText);
    return Padding(
      padding: const EdgeInsets.only(top: 8, bottom: 8),
      child: Semantics(
        header: true,
        child: Row(
          children: [
            Icon(icon, color: color),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                title,
                style: Theme.of(context).textTheme.titleMedium?.copyWith(
                  color: color,
                  fontWeight: highlight || this.color != null
                      ? FontWeight.bold
                      : null,
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// One dose: time, name, where it comes from, and its state or buttons.
/// [highlight] gives the "Now" doses a green border.
class OccurrenceTile extends ConsumerWidget {
  const OccurrenceTile({
    super.key,
    required this.occurrence,
    required this.list,
    this.highlight = false,
  });

  final Occurrence occurrence;
  final TodayList list;
  final bool highlight;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final textTheme = Theme.of(context).textTheme;
    final zone = list.timezone;
    final pending = ref.watch(
      answerControllerProvider.select((m) => m[occurrence.key]),
    );
    final now = ref.watch(clockProvider)();
    // Late doses get the warning colour and a note (SRS 6.5 rule 4a), here
    // and in the "Medication due now" card alike.
    final overdue = occurrence.isOverdueAt(now, late: overdueAfter);
    final border = overdue
        ? AppColors.statusWarning
        : (highlight ? AppColors.forestGreen : null);

    final stacked = MediaQuery.textScalerOf(context).scale(10) > 17;
    final timeColumn = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          formatInstantTime(context, occurrence.scheduledAt, zone),
          style: textTheme.titleLarge,
        ),
        if (!list.isToday(occurrence))
          Text(l10n.yesterday, style: textTheme.bodyMedium),
      ],
    );
    final detailsColumn = Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        MedicineName(
          occurrence.medicationName,
          arabicName: occurrence.medicationNameAr,
          style: textTheme.titleMedium,
        ),
        if (occurrence.dosage != null) UserText(occurrence.dosage!),
        // Where the dose comes from: an icon and words, so a
        // reminder is never taken for a prescription (BR-006).
        occurrence.isPrescribed
            ? IconLine(icon: prescribedIcon, text: l10n.labelFromDoctor)
            : IconLine(icon: reminderIcon, text: l10n.labelYourReminder),
      ],
    );
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      shape: border != null
          ? RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(12),
              side: BorderSide(color: border, width: 2),
            )
          : null,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            // At very large text (elderly mode, 2x) the time goes above the
            // details: side by side they no longer fit.
            if (stacked) ...[
              timeColumn,
              const SizedBox(height: 8),
              detailsColumn,
            ] else
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  timeColumn,
                  const SizedBox(width: 16),
                  Expanded(child: detailsColumn),
                ],
              ),
            if (overdue) ...[
              const SizedBox(height: 8),
              Row(
                key: Key('overdue-note-${occurrence.key}'),
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Icon(
                    Icons.warning_amber_rounded,
                    color: AppColors.statusWarning,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      l10n.overdueNote(
                        formatInstantTime(
                          context,
                          occurrence.scheduledAt,
                          zone,
                        ),
                        patientGender(ref),
                      ),
                      style: textTheme.bodyLarge?.copyWith(
                        color: AppColors.statusWarning,
                        fontWeight: FontWeight.bold,
                      ),
                    ),
                  ),
                ],
              ),
            ],
            const SizedBox(height: 8),
            ..._state(context, ref, l10n, pending, now),
          ],
        ),
      ),
    );
  }

  List<Widget> _state(
    BuildContext context,
    WidgetRef ref,
    AppLocalizations l10n,
    PendingAnswer? pending,
    DateTime now,
  ) {
    final controller = ref.read(answerControllerProvider.notifier);
    final zone = list.timezone;
    final stoppedNote = occurrence.sourceState == SourceState.stopped
        ? [IconLine(icon: Icons.block, text: l10n.statusMedicationStopped)]
        : const <Widget>[];

    // The server's answer wins over anything the phone is still holding.
    switch (occurrence.status) {
      case OccurrenceStatus.taken:
        return [
          IconLine(
            icon: Icons.check_circle,
            color: AppColors.statusOk,
            bold: true,
            text: l10n.statusTakenAt(
              formatInstantTime(context, occurrence.respondedAt!, zone),
            ),
          ),
        ];
      case OccurrenceStatus.skipped:
        return [
          IconLine(icon: Icons.remove_circle_outline, text: l10n.statusSkipped),
        ];
      case OccurrenceStatus.notRecorded:
        return [
          IconLine(
            icon: Icons.help_outline,
            bold: true,
            text: l10n.statusNotRecorded,
          ),
          IconLine(icon: Icons.info_outline, text: l10n.notRecordedHint),
        ];
      case OccurrenceStatus.due:
        break;
    }

    if (pending != null) {
      final label = pending.response == AnswerResponse.taken
          ? l10n.buttonTaken
          : l10n.buttonSkipped;
      return switch (pending.stage) {
        PendingStage.waiting => [
          IconLine(
            icon: pending.response == AnswerResponse.taken
                ? Icons.check_circle
                : Icons.remove_circle_outline,
            bold: true,
            text: label,
          ),
          IconLine(icon: Icons.timer_outlined, text: l10n.pendingHint),
          const SizedBox(height: 8),
          ConstrainedBox(
            constraints: const BoxConstraints(minHeight: 56),
            child: OutlinedButton.icon(
              key: Key('undo-${occurrence.key}'),
              onPressed: () => controller.undo(occurrence.key),
              icon: const Icon(Icons.undo),
              label: Text(l10n.undo, style: const TextStyle(fontSize: 18)),
            ),
          ),
        ],
        PendingStage.sending => [
          IconLine(icon: Icons.cloud_upload_outlined, text: l10n.answerSending),
        ],
        PendingStage.saved => [
          IconLine(
            icon: pending.response == AnswerResponse.taken
                ? Icons.check_circle
                : Icons.remove_circle_outline,
            color: AppColors.statusOk,
            bold: true,
            text: '$label · ${l10n.saved}',
          ),
        ],
        PendingStage.failed => [
          ErrorMessage(l10n.answerNotSaved(errorMessage(l10n, pending.error!))),
          const SizedBox(height: 8),
          ConstrainedBox(
            constraints: const BoxConstraints(minHeight: 56),
            child: FilledButton.icon(
              key: Key('retry-${occurrence.key}'),
              onPressed: () => controller.retry(occurrence.key),
              icon: const Icon(Icons.refresh),
              label: Text(l10n.retry, style: const TextStyle(fontSize: 18)),
            ),
          ),
        ],
      };
    }

    if (occurrence.sourceState == SourceState.deleted) {
      return [
        IconLine(icon: Icons.delete_outline, text: l10n.statusReminderDeleted),
      ];
    }
    if (!occurrence.canAnswerAt(now)) {
      return [
        ...stoppedNote,
        IconLine(icon: Icons.schedule, text: l10n.statusUpcoming),
      ];
    }
    return [
      ...stoppedNote,
      Row(
        children: [
          Expanded(
            child: ConstrainedBox(
              constraints: const BoxConstraints(minHeight: 56),
              child: FilledButton.icon(
                key: Key('taken-${occurrence.key}'),
                onPressed: () =>
                    controller.answer(occurrence, AnswerResponse.taken),
                icon: const Icon(Icons.check),
                label: Text(
                  l10n.buttonTaken,
                  style: const TextStyle(fontSize: 18),
                ),
              ),
            ),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: ConstrainedBox(
              constraints: const BoxConstraints(minHeight: 56),
              child: OutlinedButton.icon(
                key: Key('skipped-${occurrence.key}'),
                onPressed: () =>
                    controller.answer(occurrence, AnswerResponse.skipped),
                icon: const Icon(Icons.close),
                label: Text(
                  l10n.buttonSkipped,
                  style: const TextStyle(fontSize: 18),
                ),
              ),
            ),
          ),
        ],
      ),
      const SizedBox(height: 8),
      Align(
        alignment: AlignmentDirectional.centerStart,
        child: TextButton.icon(
          key: Key('later-${occurrence.key}'),
          style: TextButton.styleFrom(minimumSize: const Size(48, 48)),
          onPressed: () => _remindLater(context, ref, l10n),
          icon: const Icon(Icons.snooze),
          label: Text(l10n.remindLater),
        ),
      ),
    ];
  }

  /// One more notification in 15 minutes; nothing changes on the server.
  Future<void> _remindLater(
    BuildContext context,
    WidgetRef ref,
    AppLocalizations l10n,
  ) async {
    // Read from the context before waiting: it may be gone afterwards.
    final messenger = ScaffoldMessenger.of(context);
    final format = DateFormat.jm(
      Localizations.localeOf(context).toLanguageTag(),
    );
    final at = await ref
        .read(reminderSyncProvider.notifier)
        .remindLater(occurrence);
    final time = format.format(inZone(at, list.timezone));
    messenger.showSnackBar(SnackBar(content: Text(l10n.remindLaterSet(time))));
  }
}
