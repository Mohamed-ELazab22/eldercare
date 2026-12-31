import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/time/time_zones.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../auth/auth_controller.dart';
import 'medication_widgets.dart';
import 'medications_models.dart';
import 'medications_repository.dart';

/// Adherence for the last 7 or 30 days (FR-036): Taken, Skipped and Not
/// Recorded are always shown separately and never merged into one score,
/// because Not Recorded only means that no answer was given in the app
/// (BR-010). Used by the patient and, in the doctor's patient screen, by a
/// doctor with the `medications` scope ([forDoctor]: shared reminders are
/// labelled "patient-reported, unverified").
class AdherenceView extends ConsumerStatefulWidget {
  const AdherenceView({
    super.key,
    required this.patientId,
    this.forDoctor = false,
  });

  final String patientId;
  final bool forDoctor;

  @override
  ConsumerState<AdherenceView> createState() => _AdherenceViewState();
}

class _AdherenceViewState extends ConsumerState<AdherenceView> {
  int _days = 7;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final query = (patientId: widget.patientId, days: _days);
    final summary = ref.watch(adherenceProvider(query));

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        SegmentedButton<int>(
          key: const Key('adherence-period'),
          segments: [
            ButtonSegment(value: 7, label: Text(l10n.last7Days)),
            ButtonSegment(value: 30, label: Text(l10n.last30Days)),
          ],
          selected: {_days},
          onSelectionChanged: (s) => setState(() => _days = s.single),
        ),
        const SizedBox(height: 16),
        ...switch (summary) {
          AsyncData(:final value) => _content(context, l10n, value),
          AsyncError(:final error) => [
            SectionError(
              key: const Key('adherence-error'),
              message: errorMessage(l10n, error),
              onRetry: () => ref.invalidate(adherenceProvider(query)),
            ),
          ],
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

  List<Widget> _content(
    BuildContext context,
    AppLocalizations l10n,
    AdherenceSummary summary,
  ) {
    final textTheme = Theme.of(context).textTheme;
    final totals = summary.totals;
    return [
      Wrap(
        spacing: 8,
        runSpacing: 8,
        children: [
          _Count(
            key: const Key('count-taken'),
            icon: Icons.check_circle,
            label: l10n.countTaken,
            value: totals.taken,
          ),
          _Count(
            key: const Key('count-skipped'),
            icon: Icons.remove_circle_outline,
            label: l10n.countSkipped,
            value: totals.skipped,
          ),
          _Count(
            key: const Key('count-not-recorded'),
            icon: Icons.help_outline,
            label: l10n.countNotRecorded,
            value: totals.notRecorded,
          ),
          if (totals.due > 0)
            _Count(
              key: const Key('count-still-open'),
              icon: Icons.schedule,
              label: l10n.countStillOpen,
              value: totals.due,
            ),
        ],
      ),
      IconLine(icon: Icons.info_outline, text: l10n.notRecordedHint),
      if (summary.items.isEmpty) ...[
        const SizedBox(height: 16),
        EmptyState(icon: Icons.event_note, message: l10n.adherenceEmpty),
      ] else ...[
        const SizedBox(height: 16),
        Text(l10n.adherenceBySource, style: textTheme.titleMedium),
        const SizedBox(height: 8),
        for (final source in summary.bySource)
          Card(
            key: Key('source-${source.sourceId}'),
            margin: const EdgeInsets.only(bottom: AppSpace.cardGap),
            child: Padding(
              padding: AppSpace.card,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  _SourceName(
                    name: source.medicationName,
                    prescribed: source.isPrescribed,
                    state: source.sourceState,
                    forDoctor: widget.forDoctor,
                  ),
                  const SizedBox(height: 4),
                  Text(
                    l10n.adherenceCountsLine(
                      formatCount(context, source.counts.taken),
                      formatCount(context, source.counts.skipped),
                      formatCount(context, source.counts.notRecorded),
                    ),
                  ),
                ],
              ),
            ),
          ),
        const SizedBox(height: 16),
        Text(l10n.adherenceAllDoses, style: textTheme.titleMedium),
        const SizedBox(height: 8),
        for (final item in summary.items)
          _DoseRow(item: item, zone: summary.timezone),
      ],
    ];
  }
}

class _Count extends StatelessWidget {
  const _Count({
    super.key,
    required this.icon,
    required this.label,
    required this.value,
  });

  final IconData icon;
  final String label;
  final int value;

  @override
  Widget build(BuildContext context) {
    return Card(
      margin: EdgeInsets.zero,
      color: AppColors.soft,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(icon, color: AppColors.primary),
                const SizedBox(width: 8),
                Text(
                  formatCount(context, value),
                  style: Theme.of(context).textTheme.headlineSmall,
                ),
              ],
            ),
            Text(label),
          ],
        ),
      ),
    );
  }
}

/// A medication or reminder name with the icon and words that say where it
/// comes from, and whether it was stopped or deleted.
class _SourceName extends StatelessWidget {
  const _SourceName({
    required this.name,
    required this.prescribed,
    required this.state,
    required this.forDoctor,
  });

  final String name;
  final bool prescribed;
  final SourceState state;
  final bool forDoctor;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final status = switch (state) {
      SourceState.active => null,
      SourceState.stopped => l10n.medicationStopped,
      SourceState.deleted => l10n.sourceDeleted,
    };
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            Icon(
              prescribed ? prescribedIcon : reminderIcon,
              color: AppColors.primary,
            ),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                status == null ? name : '$name ($status)',
                style: Theme.of(context).textTheme.titleSmall,
              ),
            ),
          ],
        ),
        if (!prescribed)
          IconLine(
            icon: forDoctor ? Icons.report_outlined : reminderIcon,
            color: forDoctor ? AppColors.warning : AppColors.text,
            text: forDoctor
                ? l10n.patientReportedUnverified
                : l10n.labelYourReminder,
          ),
      ],
    );
  }
}

class _DoseRow extends StatelessWidget {
  const _DoseRow({required this.item, required this.zone});

  final Occurrence item;
  final String zone;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final locale = Localizations.localeOf(context).toLanguageTag();
    final at = inZone(item.scheduledAt, zone);
    final (icon, status) = switch (item.status) {
      OccurrenceStatus.taken => (Icons.check_circle, l10n.countTaken),
      OccurrenceStatus.skipped => (
        Icons.remove_circle_outline,
        l10n.countSkipped,
      ),
      OccurrenceStatus.notRecorded => (
        Icons.help_outline,
        l10n.countNotRecorded,
      ),
      OccurrenceStatus.due => (Icons.schedule, l10n.countStillOpen),
    };
    return ListTile(
      contentPadding: EdgeInsets.zero,
      leading: Icon(icon, color: AppColors.primary),
      title: MedicineName(
        item.medicationName,
        arabicName: item.medicationNameAr,
      ),
      subtitle: Text(
        '${DateFormat.MMMEd(locale).format(at)} · '
        '${DateFormat.jm(locale).format(at)}',
      ),
      trailing: Text(status),
    );
  }
}

/// The patient's own adherence history.
class MyAdherenceScreen extends ConsumerWidget {
  const MyAdherenceScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final auth = ref.watch(authControllerProvider);
    if (auth is! SignedIn) return const SizedBox.shrink();
    return Scaffold(
      appBar: AppBar(title: AppBarTitle(AppLocalizations.of(context).adherenceTitle)),
      body: SafeArea(
        child: ListView(
          padding: AppSpace.screen,
          children: [AdherenceView(patientId: auth.user.id)],
        ),
      ),
    );
  }
}
