import 'dart:math' as math;

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';
import 'package:timezone/timezone.dart' as tz;

import '../auth/auth_controller.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/time/clock.dart';
import '../../core/time/time_zones.dart';
import '../../l10n/app_localizations.dart';
import '../medications/medications_models.dart';
import '../medications/medications_repository.dart';
import '../profile/patient_gender.dart';
import '../profile/profile_models.dart';
import '../profile/profile_repository.dart';
import '../rehab/rehab_models.dart';
import '../rehab/rehab_repository.dart';

/// The patient Home's two summary cards (final M16 pass): medicines and
/// exercises over the last 7 days (today and the 6 days before, in the
/// patient's time zone). Both use data the app already loads elsewhere: the
/// adherence summary (`GET /patients/{id}/adherence?days=7`) and the
/// patient's exercise times (`GET /me/exercise-occurrences`).

/// Fewer answered doses than this and the card shows "—" with "Not enough
/// data yet" instead of a percentage.
const minAnsweredDoses = 3;

/// The medicines card: the share of answered doses marked Taken, and one
/// bar per day. Not Recorded doses are left out: they mean "no answer in the
/// app", never "missed" (SRS 6.5).
class AdherenceWeek {
  const AdherenceWeek({required this.percent, required this.days});

  /// Taken out of Taken + Skipped, 0–100; null with too few answers.
  final int? percent;

  /// Oldest day first, today last. The day's Taken share from 0 to 1; null
  /// on a day with no answered dose.
  final List<double?> days;
}

/// The 7 calendar days ending today in [zone], oldest first.
List<DateTime> lastSevenDays(DateTime now, String zone) {
  final today = inZone(now, zone);
  return [
    for (var back = 6; back >= 0; back--)
      DateTime(today.year, today.month, today.day - back),
  ];
}

DateTime _dayOf(DateTime instant, String zone) {
  final local = inZone(instant, zone);
  return DateTime(local.year, local.month, local.day);
}

AdherenceWeek adherenceWeek(AdherenceSummary summary, DateTime now) {
  final days = lastSevenDays(now, summary.timezone);
  final taken = {for (final d in days) d: 0};
  final answered = {for (final d in days) d: 0};
  for (final item in summary.items) {
    if (item.status != OccurrenceStatus.taken &&
        item.status != OccurrenceStatus.skipped) {
      continue;
    }
    final day = _dayOf(item.scheduledAt, summary.timezone);
    if (!answered.containsKey(day)) continue;
    answered[day] = answered[day]! + 1;
    if (item.status == OccurrenceStatus.taken) taken[day] = taken[day]! + 1;
  }
  final total = summary.totals.taken + summary.totals.skipped;
  return AdherenceWeek(
    percent: total < minAnsweredDoses
        ? null
        : (100 * summary.totals.taken / total).round(),
    days: [
      for (final d in days) answered[d] == 0 ? null : taken[d]! / answered[d]!,
    ],
  );
}

/// The exercises card: on how many of the last 7 days at least one exercise
/// was marked done. [planned] is false when no exercise was scheduled at all
/// (no active plan), so the card does not show "0 of 7".
class ExerciseWeek {
  const ExerciseWeek({required this.doneDays, required this.planned});

  final int doneDays;
  final bool planned;
}

ExerciseWeek exerciseWeek(
  List<UpcomingExercise> items,
  DateTime now,
  String zone,
) {
  final days = lastSevenDays(now, zone).toSet();
  final done = <DateTime>{};
  var planned = false;
  for (final item in items) {
    final day = _dayOf(item.scheduledAt, zone);
    if (!days.contains(day)) continue;
    planned = true;
    if (item.status == 'completed') done.add(day);
  }
  return ExerciseWeek(doneDays: done.length, planned: planned);
}

final _weekAdherenceProvider = FutureProvider.autoDispose<AdherenceWeek>((
  ref,
) async {
  final auth = ref.watch(authControllerProvider);
  if (auth is! SignedIn) throw StateError('not signed in');
  final summary = await ref.watch(
    adherenceProvider((patientId: auth.user.id, days: 7)).future,
  );
  return adherenceWeek(summary, ref.read(clockProvider)());
}, retry: (_, _) => null);

final _weekExercisesProvider = FutureProvider.autoDispose<ExerciseWeek>((
  ref,
) async {
  final profile = await ref.watch(myProfileProvider.future);
  final zone = profile is PatientProfile ? profile.timezone : 'Africa/Cairo';
  final now = ref.read(clockProvider)();
  final first = lastSevenDays(now, zone).first;
  final from = tz.TZDateTime(
    locationFor(zone),
    first.year,
    first.month,
    first.day,
  );
  final items = await ref
      .watch(rehabRepositoryProvider)
      .myExerciseOccurrences(from, now);
  return exerciseWeek(items, now, zone);
}, retry: (_, _) => null);

/// The two cards, side by side; stacked at large text, where two columns
/// would squeeze the words. A card whose data cannot be loaded is left out,
/// so Home never shows an error here (each screen has its own).
///
/// Kept alive when Home's list scrolls it out of view: otherwise the list
/// would drop it, its data would be thrown away and loaded again when it came
/// back, and its height would change each time (the list jumping).
class WeekSummaryCards extends ConsumerStatefulWidget {
  const WeekSummaryCards({super.key});

  /// Above this text scale the cards are stacked.
  static const stackAbove = 1.3;

  @override
  ConsumerState<WeekSummaryCards> createState() => _WeekSummaryCardsState();
}

class _WeekSummaryCardsState extends ConsumerState<WeekSummaryCards>
    with AutomaticKeepAliveClientMixin {
  @override
  bool get wantKeepAlive => true;

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final adherence = ref.watch(_weekAdherenceProvider);
    final exercises = ref.watch(_weekExercisesProvider);
    final cards = [
      if (!adherence.hasError) _AdherenceCard(week: adherence.value),
      if (!exercises.hasError) _ExercisesCard(week: exercises.value),
    ];
    if (cards.isEmpty) return const SizedBox.shrink();
    final stacked = MediaQuery.textScalerOf(context).scale(1) > WeekSummaryCards.stackAbove;
    return Padding(
      key: const Key('week-summary'),
      padding: const EdgeInsets.only(bottom: AppSpace.cardGap),
      child: stacked || cards.length == 1
          ? Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                for (var i = 0; i < cards.length; i++) ...[
                  if (i > 0) const SizedBox(height: AppSpace.cardGap),
                  cards[i],
                ],
              ],
            )
          : IntrinsicHeight(
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Expanded(child: cards[0]),
                  const SizedBox(width: AppSpace.cardGap),
                  Expanded(child: cards[1]),
                ],
              ),
            ),
    );
  }
}

/// One summary card: an icon and title, a large value, and a caption.
class _SummaryCard extends StatelessWidget {
  const _SummaryCard({
    super.key,
    required this.icon,
    required this.title,
    required this.value,
    required this.caption,
    this.chart,
  });

  final IconData icon;
  final String title;

  /// Null while loading.
  final String? value;
  final String? caption;
  final Widget? chart;

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: AppSpace.card,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(icon, color: AppColors.primary),
                const SizedBox(width: AppSpace.s),
                Expanded(child: Text(title, style: text.titleMedium)),
              ],
            ),
            const SizedBox(height: AppSpace.m),
            if (value == null)
              const SizedBox(
                height: 32,
                child: Align(
                  alignment: AlignmentDirectional.centerStart,
                  child: SizedBox.square(
                    dimension: 20,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  ),
                ),
              )
            else
              Text(
                value!,
                style: text.headlineMedium?.copyWith(color: AppColors.primary),
              ),
            if (caption != null) ...[
              const SizedBox(height: AppSpace.xs),
              Text(caption!, style: text.bodySmall),
            ],
            if (chart != null) ...[const SizedBox(height: AppSpace.m), chart!],
          ],
        ),
      ),
    );
  }
}

class _AdherenceCard extends ConsumerWidget {
  const _AdherenceCard({required this.week});

  final AdherenceWeek? week;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final week = this.week;
    final percent = week?.percent;
    return _SummaryCard(
      key: const Key('adherence-summary'),
      icon: Icons.medication_outlined,
      title: l10n.homeAdherenceTitle,
      value: week == null
          ? null
          : percent == null
          ? '—'
          : l10n.homeAdherencePercent(percent),
      caption: week == null
          ? null
          : percent == null
          ? l10n.homeNotEnoughData
          : l10n.homeAdherenceCaption(patientGender(ref)),
      chart: percent == null ? null : _DayBars(days: week!.days),
    );
  }
}

class _ExercisesCard extends ConsumerWidget {
  const _ExercisesCard({required this.week});

  final ExerciseWeek? week;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final week = this.week;
    return _SummaryCard(
      key: const Key('exercises-summary'),
      icon: Icons.accessibility_new,
      title: l10n.homeExercisesTitle,
      value: week == null
          ? null
          : week.planned
          ? l10n.homeExercisesDays(week.doneDays, 7)
          : '—',
      caption: week == null
          ? null
          : week.planned
          ? l10n.homeExercisesCaption(patientGender(ref))
          : l10n.homeNoExercisesPlanned,
    );
  }
}

/// Seven small bars, oldest day first (on the reading side), today last.
/// A day with no answered dose shows only the light track. Neutral colours
/// only: never red, because a low day is not a fault (UI/UX guide).
class _DayBars extends StatelessWidget {
  const _DayBars({required this.days});

  final List<double?> days;

  static const height = 28.0;

  @override
  Widget build(BuildContext context) => ExcludeSemantics(
    child: SizedBox(
      key: const Key('adherence-bars'),
      height: height,
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.end,
        children: [
          for (var i = 0; i < days.length; i++) ...[
            if (i > 0) const SizedBox(width: AppSpace.xs),
            Expanded(
              child: Container(
                height: height,
                alignment: Alignment.bottomCenter,
                decoration: BoxDecoration(
                  color: AppColors.soft,
                  borderRadius: BorderRadius.circular(3),
                ),
                child: days[i] == null
                    ? null
                    : FractionallySizedBox(
                        heightFactor: math.max(days[i]!, 0.08),
                        widthFactor: 1,
                        child: DecoratedBox(
                          decoration: BoxDecoration(
                            color: AppColors.primary,
                            borderRadius: BorderRadius.circular(3),
                          ),
                        ),
                      ),
              ),
            ),
          ],
        ],
      ),
    ),
  );
}
