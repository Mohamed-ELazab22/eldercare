import 'dart:math' as math;

import 'package:fl_chart/fl_chart.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/text/bidi.dart';
import '../../core/theme/app_colors.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../care/care_widgets.dart' show formatDateTime;
import '../food/food_log_sections.dart';
import 'progress_models.dart';
import 'progress_repository.dart';

/// The Patient progress screen (FR-026; ADR-031): weekly medication
/// adherence, exercise pain over time and a timeline of events.
///
/// The backend sends only the parts this viewer may see: a doctor gets each
/// part within the consent scopes the patient gave them; a physiotherapist
/// (through their accepted referral) gets only the rehabilitation parts.
class PatientProgressScreen extends ConsumerWidget {
  const PatientProgressScreen({
    super.key,
    required this.source,
    this.patientName,
  });

  final ProgressSource source;
  final String? patientName;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final progress = ref.watch(progressProvider(source));
    final isPhysio = source is ReferralSource;
    return Scaffold(
      appBar: AppBar(
        title: Text(
          patientName == null
              ? l10n.progressTitle
              : '${l10n.progressTitle} · ${isolatedPart(patientName!)}',
        ),
      ),
      body: SafeArea(
        child: switch (progress) {
          AsyncValue(:final value?) => RefreshIndicator(
            onRefresh: () => ref.refresh(progressProvider(source).future),
            child: ListView(
              padding: const EdgeInsets.all(16),
              children: [
                // The physiotherapist never sees medication adherence, so the
                // section is left out instead of shown as "not shared".
                if (!isPhysio)
                  _Section(
                    key: const Key('progress-adherence'),
                    title: l10n.progressAdherenceTitle,
                    child: value.adherence == null
                        ? _Note(l10n.progressNotShared)
                        : _AdherencePart(weeks: value.adherence!),
                  ),
                // M11 (ADR-037): the food diary and known food interactions,
                // under the same `medications` scope as adherence.
                if (source case PatientSource(:final patientId))
                  value.medicationsShared
                      ? FoodLogSections(patientId: patientId)
                      : _Section(
                          key: const Key('food-diary'),
                          title: l10n.foodDiaryTitle,
                          child: _Note(l10n.progressNotShared),
                        ),
                // M13 (ADR-039): the daily mind exercise trend, doctors only,
                // under `medical_records`; always with the fixed note.
                if (source is PatientSource)
                  _Section(
                    key: const Key('progress-mind'),
                    title: l10n.progressMindTitle,
                    child: value.mind == null
                        ? _Note(l10n.progressNotShared)
                        : _MindPart(weeks: value.mind!),
                  ),
                _Section(
                  key: const Key('progress-pain'),
                  title: l10n.progressPainTitle,
                  child: value.pain == null
                      ? _Note(l10n.progressNotShared)
                      : _PainPart(points: value.pain!),
                ),
                _Section(
                  key: const Key('progress-events'),
                  title: l10n.progressTimelineTitle,
                  child: value.events.isEmpty
                      ? _Note(l10n.progressNoEvents)
                      : Column(
                          children: [
                            for (final (i, e) in value.events.indexed)
                              _EventTile(event: e, index: i),
                          ],
                        ),
                ),
              ],
            ),
          ),
          AsyncValue(:final error?) => ErrorView(
            message: errorMessage(l10n, error),
            onRetry: () => ref.invalidate(progressProvider(source)),
          ),
          _ => const LoadingView(),
        },
      ),
    );
  }
}

class _Section extends StatelessWidget {
  const _Section({super.key, required this.title, required this.child});

  final String title;
  final Widget child;

  @override
  Widget build(BuildContext context) => Card(
    margin: const EdgeInsets.only(bottom: 16),
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(title, style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 12),
          child,
        ],
      ),
    ),
  );
}

class _Note extends StatelessWidget {
  const _Note(this.text);
  final String text;

  @override
  Widget build(BuildContext context) => Text(
    text,
    style: Theme.of(context).textTheme.bodyMedium
        ?.copyWith(fontStyle: FontStyle.italic),
  );
}

Widget _axisText(String text) =>
    Text(text, style: const TextStyle(fontSize: 12));

/// Weekly bars: the share of answered doses that were taken. A week with no
/// answered dose has no bar (it is not 0%: nothing is known, BR-010).
class _AdherencePart extends StatelessWidget {
  const _AdherencePart({required this.weeks});

  final List<WeekAdherence> weeks;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final locale = Localizations.localeOf(context).toLanguageTag();
    final dayMonth = DateFormat.Md(locale);
    String range(WeekAdherence w) =>
        '${dayMonth.format(w.weekStart)}–${dayMonth.format(w.weekEnd)}';
    final answered = weeks.any((w) => w.takenPercent != null);

    final chart = SizedBox(
      height: 200,
      // Time runs left to right in both languages (as in the vitals chart).
      child: Directionality(
        textDirection: TextDirection.ltr,
        child: BarChart(
          BarChartData(
            minY: 0,
            maxY: 100,
            barTouchData: BarTouchData(enabled: false),
            borderData: FlBorderData(show: false),
            gridData: const FlGridData(
              drawVerticalLine: false,
              horizontalInterval: 25,
            ),
            barGroups: [
              for (final (i, w) in weeks.indexed)
                BarChartGroupData(
                  x: i,
                  barRods: [
                    BarChartRodData(
                      toY: (w.takenPercent ?? 0).toDouble(),
                      width: 14,
                      color: (w.takenPercent ?? 100) < 70
                          ? AppColors.statusWarning
                          : AppColors.forestGreen,
                      borderRadius: BorderRadius.circular(3),
                    ),
                  ],
                ),
            ],
            titlesData: FlTitlesData(
              topTitles: const AxisTitles(),
              rightTitles: const AxisTitles(),
              leftTitles: AxisTitles(
                sideTitles: SideTitles(
                  showTitles: true,
                  reservedSize: 44,
                  interval: 25,
                  getTitlesWidget: (value, meta) => SideTitleWidget(
                    meta: meta,
                    child: _axisText('${value.round()}%'),
                  ),
                ),
              ),
              bottomTitles: AxisTitles(
                sideTitles: SideTitles(
                  showTitles: true,
                  reservedSize: 28,
                  getTitlesWidget: (value, meta) {
                    final i = value.round();
                    // Every other week, so the dates do not overlap.
                    final show = i.isEven || i == weeks.length - 1;
                    return SideTitleWidget(
                      meta: meta,
                      child: _axisText(
                        show && i < weeks.length
                            ? dayMonth.format(weeks[i].weekStart)
                            : '',
                      ),
                    );
                  },
                ),
              ),
            ),
          ),
        ),
      ),
    );

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (!answered)
          _Note(l10n.progressNoAnswers)
        else
          Semantics(
            key: const Key('adherence-chart'),
            label: l10n.progressAdherenceChart(weeks.length),
            child: ExcludeSemantics(child: chart),
          ),
        const SizedBox(height: 8),
        Text(l10n.progressAdherenceHint),
        ExpansionTile(
          key: const Key('adherence-numbers'),
          tilePadding: EdgeInsets.zero,
          title: Text(l10n.progressShowNumbers),
          children: [
            for (final w in weeks.reversed)
              Align(
                alignment: AlignmentDirectional.centerStart,
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: 4),
                  child: Text(
                    l10n.progressWeekLine(
                      ltrPart(range(w)),
                      w.taken,
                      w.skipped,
                      w.notRecorded,
                    ),
                  ),
                ),
              ),
          ],
        ),
      ],
    );
  }
}

/// Daily mind exercises (M13, ADR-039): bars for days played (0-7) and a line
/// for the share correct. A week with fewer than 3 days has no point on the
/// line (a gap, not a drop). The note above it is always shown.
class _MindPart extends StatelessWidget {
  const _MindPart({required this.weeks});

  final List<WeekMind> weeks;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final locale = Localizations.localeOf(context).toLanguageTag();
    final dayMonth = DateFormat.Md(locale);
    String range(WeekMind w) =>
        '${dayMonth.format(w.weekStart)}–${dayMonth.format(w.weekEnd)}';
    final played = weeks.any((w) => w.daysPlayed > 0);

    // Days use the same 0-100 scale as the share: 7 days = 100.
    final chart = SizedBox(
      height: 200,
      child: Directionality(
        textDirection: TextDirection.ltr,
        child: Stack(
          children: [
            BarChart(
              BarChartData(
                // Each bar centred in its own slot, where the line chart
                // drawn on top puts that week's point.
                alignment: BarChartAlignment.spaceAround,
                minY: 0,
                maxY: 100,
                barTouchData: BarTouchData(enabled: false),
                borderData: FlBorderData(show: false),
                gridData: const FlGridData(
                  drawVerticalLine: false,
                  horizontalInterval: 25,
                ),
                titlesData: _mindTitles(weeks, dayMonth),
                barGroups: [
                  for (final (i, w) in weeks.indexed)
                    BarChartGroupData(
                      x: i,
                      barRods: [
                        BarChartRodData(
                          toY: w.daysPlayed * 100 / 7,
                          width: 14,
                          color: AppColors.softSage,
                          borderSide: const BorderSide(
                            color: AppColors.forestGreen,
                          ),
                          borderRadius: BorderRadius.circular(3),
                        ),
                      ],
                    ),
                ],
              ),
            ),
            LineChart(
              LineChartData(
                minX: -0.5,
                maxX: weeks.length - 0.5,
                minY: 0,
                maxY: 100,
                lineTouchData: const LineTouchData(enabled: false),
                borderData: FlBorderData(show: false),
                gridData: const FlGridData(show: false),
                titlesData: _mindTitles(weeks, dayMonth, hidden: true),
                lineBarsData: [
                  LineChartBarData(
                    spots: [
                      for (final (i, w) in weeks.indexed)
                        w.correctPercent == null
                            ? FlSpot.nullSpot
                            : FlSpot(
                                i.toDouble(),
                                w.correctPercent!.toDouble(),
                              ),
                    ],
                    color: AppColors.forestGreen,
                    barWidth: 3,
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          key: const Key('progress-mind-note'),
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Icon(Icons.info_outline, color: AppColors.forestGreen),
            const SizedBox(width: 8),
            Expanded(child: Text(l10n.progressMindNote)),
          ],
        ),
        const SizedBox(height: 12),
        if (!played)
          _Note(l10n.progressMindNone)
        else ...[
          Semantics(
            key: const Key('mind-chart'),
            label: l10n.progressMindChart(weeks.length),
            child: ExcludeSemantics(child: chart),
          ),
          const SizedBox(height: 8),
          Text(l10n.progressMindDaysHint),
          Text(l10n.progressMindShareHint),
          ExpansionTile(
            key: const Key('mind-numbers'),
            tilePadding: EdgeInsets.zero,
            title: Text(l10n.progressShowNumbers),
            children: [
              for (final w in weeks.reversed)
                Align(
                  alignment: AlignmentDirectional.centerStart,
                  child: Padding(
                    padding: const EdgeInsets.symmetric(vertical: 4),
                    child: Text(
                      w.correctPercent == null
                          ? l10n.progressMindWeekLineNoShare(
                              ltrPart(range(w)),
                              w.daysPlayed,
                            )
                          : l10n.progressMindWeekLine(
                              ltrPart(range(w)),
                              w.daysPlayed,
                              w.correctPercent!,
                            ),
                    ),
                  ),
                ),
            ],
          ),
        ],
      ],
    );
  }
}

/// Axis labels for the mind chart; the line chart drawn on top reserves the
/// same space with empty labels so both charts line up.
FlTitlesData _mindTitles(
  List<WeekMind> weeks,
  DateFormat dayMonth, {
  bool hidden = false,
}) => FlTitlesData(
  topTitles: const AxisTitles(),
  rightTitles: const AxisTitles(),
  leftTitles: AxisTitles(
    sideTitles: SideTitles(
      showTitles: true,
      reservedSize: 44,
      interval: 25,
      getTitlesWidget: (value, meta) => SideTitleWidget(
        meta: meta,
        child: _axisText(hidden ? '' : '${value.round()}%'),
      ),
    ),
  ),
  bottomTitles: AxisTitles(
    sideTitles: SideTitles(
      showTitles: true,
      reservedSize: 28,
      interval: 1,
      getTitlesWidget: (value, meta) {
        final i = value.round();
        final show =
            !hidden && (i.isEven || i == weeks.length - 1) && value == i;
        return SideTitleWidget(
          meta: meta,
          child: _axisText(
            show && i >= 0 && i < weeks.length
                ? dayMonth.format(weeks[i].weekStart)
                : '',
          ),
        );
      },
    ),
  ),
);

/// Pain ratings over time, with a line at 7 (high pain, FR-068).
class _PainPart extends StatelessWidget {
  const _PainPart({required this.points});

  final List<PainPoint> points;

  static const _hour = 3600 * 1000;

  double _x(DateTime t) => t.millisecondsSinceEpoch / _hour;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    if (points.isEmpty) return _Note(l10n.progressNoPain);
    final locale = Localizations.localeOf(context).toLanguageTag();
    final spots = [
      for (final p in points) FlSpot(_x(p.scheduledAt), p.painLevel.toDouble()),
    ];
    final minX = spots.first.x;
    final maxX = math.max(spots.last.x, minX + 24);

    final chart = SizedBox(
      height: 200,
      child: Directionality(
        textDirection: TextDirection.ltr,
        child: LineChart(
          LineChartData(
            minX: minX,
            maxX: maxX,
            minY: 0,
            maxY: 10,
            lineTouchData: const LineTouchData(enabled: false),
            borderData: FlBorderData(show: false),
            gridData: const FlGridData(
              drawVerticalLine: false,
              horizontalInterval: 2,
            ),
            extraLinesData: ExtraLinesData(
              horizontalLines: [
                HorizontalLine(
                  y: 7,
                  color: AppColors.statusError,
                  strokeWidth: 1.5,
                  dashArray: [6, 4],
                ),
              ],
            ),
            lineBarsData: [
              LineChartBarData(
                spots: spots,
                color: AppColors.forestGreen,
                barWidth: 3,
                dotData: FlDotData(
                  getDotPainter: (spot, _, _, _) => FlDotCirclePainter(
                    radius: 4,
                    color: spot.y >= 7
                        ? AppColors.statusError
                        : AppColors.forestGreen,
                  ),
                ),
              ),
            ],
            titlesData: FlTitlesData(
              topTitles: const AxisTitles(),
              rightTitles: const AxisTitles(),
              leftTitles: AxisTitles(
                sideTitles: SideTitles(
                  showTitles: true,
                  reservedSize: 32,
                  interval: 2,
                  getTitlesWidget: (value, meta) => SideTitleWidget(
                    meta: meta,
                    child: _axisText(meta.formattedValue),
                  ),
                ),
              ),
              bottomTitles: AxisTitles(
                sideTitles: SideTitles(
                  showTitles: true,
                  reservedSize: 28,
                  minIncluded: false,
                  maxIncluded: false,
                  interval: (maxX - minX) / 3,
                  getTitlesWidget: (value, meta) => SideTitleWidget(
                    meta: meta,
                    child: _axisText(
                      DateFormat.Md(locale).format(
                        DateTime.fromMillisecondsSinceEpoch(
                          (value * _hour).round(),
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );

    final high = points.where((p) => p.painLevel >= 7).length;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Semantics(
          key: const Key('pain-chart'),
          label: l10n.progressPainChart(points.length, high),
          child: ExcludeSemantics(child: chart),
        ),
        const SizedBox(height: 8),
        Text(l10n.progressPainHint),
      ],
    );
  }
}

class _EventTile extends StatelessWidget {
  const _EventTile({required this.event, required this.index});

  final ProgressEvent event;
  final int index;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final e = event;
    final label = isolatedPart(e.label ?? '');
    final title = switch (e.kind) {
      'medication_added' => l10n.eventMedicationAdded(label),
      'medication_changed' => l10n.eventMedicationChanged(label),
      'medication_stopped' => l10n.eventMedicationStopped(label),
      'referral_sent' => l10n.eventReferralSent(label),
      'referral_accepted' => l10n.eventReferralAccepted(label),
      'referral_completed' => l10n.eventReferralCompleted,
      'referral_cancelled' => l10n.eventReferralCancelled,
      'referral_rejected' => l10n.eventReferralRejected,
      'report_added' => l10n.eventReportAdded(
        e.label == 'final_report' ? l10n.finalReport : l10n.progressNote,
      ),
      _ => l10n.notifGeneric,
    };
    final icon = switch (e.kind) {
      'medication_added' ||
      'medication_changed' ||
      'medication_stopped' => Icons.medication_outlined,
      'report_added' => Icons.description_outlined,
      _ => Icons.accessibility_new,
    };
    final when = formatDateTime(context, e.at);
    return ListTile(
      key: Key('event-$index'),
      contentPadding: EdgeInsets.zero,
      leading: Icon(icon),
      title: Text(title),
      subtitle: Text(
        e.actorName == null || e.kind == 'referral_accepted'
            ? when
            : '$when · ${l10n.eventBy(isolatedPart(e.actorName!))}',
      ),
    );
  }
}
