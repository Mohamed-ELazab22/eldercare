import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/text/bidi.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_spacing.dart';
import '../../l10n/app_localizations.dart';
import 'food_models.dart';
import 'food_repository.dart';

/// The doctor's food sections on Patient progress (M11, ADR-037), shown only
/// when the patient shares `medications` with this doctor:
/// 1. "Food diary": every food logged in the last 7 days, plainly, with no
///    warning per item (dietary context without alarm fatigue);
/// 2. "Known interactions": only DDInter food rows with the shared medicines.
/// Nothing is ever shown as safe: one fixed note says what is not checked.
class FoodLogSections extends ConsumerWidget {
  const FoodLogSections({super.key, required this.patientId});

  final String patientId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final log = ref.watch(foodLogProvider(patientId));
    return switch (log) {
      AsyncValue(:final value?) => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          _Card(
            key: const Key('food-diary'),
            title: l10n.foodDiaryTitle,
            child: _Diary(log: value),
          ),
          _Card(
            key: const Key('food-known'),
            title: l10n.foodKnownTitle,
            child: _Known(log: value),
          ),
        ],
      ),
      AsyncValue(:final error?) => _Card(
        key: const Key('food-diary'),
        title: l10n.foodDiaryTitle,
        child: Text(errorMessage(l10n, error)),
      ),
      _ => const Padding(
        padding: EdgeInsets.all(16),
        child: Center(child: CircularProgressIndicator()),
      ),
    };
  }
}

class _Card extends StatelessWidget {
  const _Card({super.key, required this.title, required this.child});

  final String title;
  final Widget child;

  @override
  Widget build(BuildContext context) => Card(
    margin: const EdgeInsets.only(bottom: AppSpace.cardGap),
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

String _dayLabel(BuildContext context, DateTime day) =>
    DateFormat.MMMEd(Localizations.localeOf(context).toLanguageTag())
        .format(day);

class _Diary extends StatelessWidget {
  const _Diary({required this.log});

  final FoodLog log;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final lang = Localizations.localeOf(context).languageCode;
    final alcohol = switch (log.alcohol) {
      'yes' => l10n.foodAlcoholYes,
      'no' => l10n.foodAlcoholNo,
      'prefer_not' => l10n.foodAlcoholPreferNot,
      _ => l10n.foodAlcoholNotAnswered,
    };
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final (i, day) in log.diary.indexed)
          Padding(
            key: Key('food-day-$i'),
            padding: const EdgeInsets.only(bottom: 8),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                SizedBox(
                  width: 110,
                  child: Text(
                    _dayLabel(context, day.date),
                    style: const TextStyle(fontWeight: FontWeight.w600),
                  ),
                ),
                Expanded(
                  child: Text(
                    !day.answered
                        ? l10n.foodNotRecorded
                        : day.noneOfThese
                        ? l10n.foodDiaryNone
                        : [
                            for (final item in day.items)
                              item.otherText == null
                                  ? item.label(lang)
                                  : '${item.label(lang)}: '
                                        '${isolatedPart(item.otherText!)}',
                          ].join(lang == 'ar' ? '، ' : ', '),
                    style: day.answered
                        ? null
                        : const TextStyle(color: AppColors.muted),
                  ),
                ),
              ],
            ),
          ),
        const Divider(),
        Text(l10n.foodAlcoholAnswer(alcohol), key: const Key('food-alcohol')),
      ],
    );
  }
}

class _Known extends StatelessWidget {
  const _Known({required this.log});

  final FoodLog log;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final lang = Localizations.localeOf(context).languageCode;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (log.interactions.isEmpty)
          Text(l10n.foodKnownEmpty, key: const Key('food-known-empty'))
        else
          for (final (i, item) in log.interactions.indexed)
            _InteractionTile(key: Key('food-interaction-$i'), item: item),
        const SizedBox(height: 12),
        Text(
          l10n.foodKnownNote,
          key: const Key('food-known-note'),
          style: Theme.of(context).textTheme.bodySmall,
        ),
        if (log.medicinesWithoutFoodData.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text(
              l10n.foodNotChecked(
                [
                  for (final m in log.medicinesWithoutFoodData)
                    isolatedPart(m.name),
                ].join(lang == 'ar' ? '، ' : ', '),
              ),
              key: const Key('food-not-checked'),
              style: Theme.of(context).textTheme.bodySmall,
            ),
          ),
      ],
    );
  }
}

class _InteractionTile extends StatelessWidget {
  const _InteractionTile({super.key, required this.item});

  final KnownFoodInteraction item;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final lang = Localizations.localeOf(context).languageCode;
    final level = switch (item.severity) {
      'major' => l10n.severityMajor,
      'moderate' => l10n.severityModerate,
      'minor' => l10n.severityMinor,
      _ => l10n.severityUnknown,
    };
    final color = switch (item.severity) {
      'major' => AppColors.alert,
      'moderate' => AppColors.warning,
      _ => AppColors.text,
    };
    final medicine = isolatedPart(item.medicine.name);
    final dates = [for (final d in item.dates) _dayLabel(context, d)]
        .join(lang == 'ar' ? '، ' : ', ');
    return ExpansionTile(
      tilePadding: EdgeInsets.zero,
      leading: Icon(Icons.restaurant_outlined, color: color),
      title: Text(l10n.foodInteractionTitle(item.foodLabel(lang), medicine)),
      subtitle: Text(level, style: TextStyle(color: color)),
      expandedCrossAxisAlignment: CrossAxisAlignment.start,
      childrenPadding: const EdgeInsets.only(bottom: 12),
      children: [
        Text(
          l10n.foodInteractionMatched(
            isolatedPart(item.ingredient),
            isolatedPart(item.ddinterFoodItem),
          ),
        ),
        if (item.medicine.patientReported) Text(l10n.patientReportedUnverified),
        if (item.fromSettings) Text(l10n.foodFromSettings),
        Text(l10n.foodLoggedOn(dates)),
        if (item.management != null) ...[
          const SizedBox(height: 4),
          // DDInter's own words, in English, as the source gives them.
          Directionality(
            textDirection: TextDirection.ltr,
            child: Text(item.management!),
          ),
        ],
        const SizedBox(height: 4),
        Text(
          l10n.foodSource(ltrPart(item.sourceVersion)),
          style: Theme.of(context).textTheme.bodySmall,
        ),
      ],
    );
  }
}
