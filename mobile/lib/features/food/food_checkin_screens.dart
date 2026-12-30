import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/theme/app_colors.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../profile/patient_gender.dart';
import 'food_models.dart';
import 'food_repository.dart';

/// The patient's side of the food check-in (M11, ADR-037).
///
/// What the patient may see is fixed: "Saved, thank you", and for a chip the
/// server marks (a Major with one of their medicines) one calm line telling
/// them to ask their doctor. Never a medicine, a level, the word
/// "interaction", "safe", or advice to avoid or stop a food.

/// Home card: asks once a day until today is answered, then shows the answer.
/// Shows nothing while loading or on an error, so Home never fills with
/// food-related warnings.
class FoodCheckinCard extends ConsumerWidget {
  const FoodCheckinCard({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final today = ref.watch(foodTodayProvider).value;
    if (today == null) return const SizedBox.shrink();
    final checkin = today.checkin;
    final chips = ref.watch(foodChipsProvider).value ?? const <FoodChip>[];
    final lang = Localizations.localeOf(context).languageCode;
    final names = {for (final c in chips) c.key: c.label(lang)};
    final answer = checkin == null
        ? null
        : checkin.noneOfThese
        ? l10n.foodNoneOfThese
        : [for (final k in checkin.chipKeys) names[k] ?? k]
              .join(lang == 'ar' ? '، ' : ', ');
    return Card(
      key: const Key('food-checkin-card'),
      margin: const EdgeInsets.only(bottom: 16),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                const Icon(Icons.restaurant_outlined),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    l10n.foodCheckinTitle(patientGender(ref)),
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                ),
              ],
            ),
            if (answer != null) ...[
              const SizedBox(height: 8),
              Text(
                l10n.foodTodayAnswered(answer),
                key: const Key('food-today'),
              ),
            ],
            const SizedBox(height: 12),
            ConstrainedBox(
              constraints: const BoxConstraints(minHeight: 56),
              child: FilledButton(
                key: const Key('food-checkin-open'),
                onPressed: () => context.push('/patient/food'),
                child: Text(
                  answer == null
                      ? l10n.foodCheckinOpen
                      : l10n.foodCheckinChange,
                  style: const TextStyle(fontSize: 18),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// The calm line, for one chip or (alcohol) without naming anything.
class CalmLine extends ConsumerWidget {
  const CalmLine({super.key, this.food});

  final String? food;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final gender = patientGender(ref);
    return Padding(
      padding: const EdgeInsets.only(top: 12),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Icon(Icons.info_outline, color: AppColors.forestGreen),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              food == null
                  ? l10n.foodCalmLineGeneral(gender)
                  : l10n.foodCalmLine(food!, gender),
              style: const TextStyle(fontSize: 18),
            ),
          ),
        ],
      ),
    );
  }
}

class FoodCheckinScreen extends ConsumerStatefulWidget {
  const FoodCheckinScreen({super.key});

  @override
  ConsumerState<FoodCheckinScreen> createState() => _FoodCheckinScreenState();
}

class _FoodCheckinScreenState extends ConsumerState<FoodCheckinScreen> {
  final _chosen = <String>{};
  bool _none = false;
  final _other = TextEditingController();
  bool _prefilled = false;
  bool _busy = false;
  String? _error;
  FoodSaved? _saved;

  @override
  void dispose() {
    _other.dispose();
    super.dispose();
  }

  void _prefill(FoodToday today) {
    if (_prefilled) return;
    _prefilled = true;
    final checkin = today.checkin;
    if (checkin == null) return;
    _chosen.addAll(checkin.chipKeys);
    _none = checkin.noneOfThese;
    _other.text = checkin.otherText ?? '';
  }

  void _toggle(String key) => setState(() {
    _error = null;
    _none = false;
    if (!_chosen.remove(key)) _chosen.add(key);
  });

  void _toggleNone() => setState(() {
    _error = null;
    _none = !_none;
    if (_none) _chosen.clear();
  });

  Future<void> _save(List<FoodChip> chips) async {
    final l10n = AppLocalizations.of(context);
    if (!_none && _chosen.isEmpty) {
      setState(() => _error = l10n.foodChooseSomething);
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final order = [for (final c in chips) c.key];
      final saved = await ref
          .read(foodRepositoryProvider)
          .save(
            chipKeys: [
              for (final k in order)
                if (_chosen.contains(k)) k,
            ],
            noneOfThese: _none,
            otherText: _chosen.contains('other') ? _other.text : null,
          );
      ref.invalidate(foodTodayProvider);
      if (mounted) setState(() => _saved = saved);
    } catch (e) {
      if (mounted) setState(() => _error = errorMessage(l10n, e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final chips = ref.watch(foodChipsProvider);
    final today = ref.watch(foodTodayProvider);
    return Scaffold(
      appBar: AppBar(
        title: Text(l10n.foodCheckinTitle(patientGender(ref))),
        actions: [
          IconButton(
            key: const Key('food-settings-open'),
            tooltip: l10n.foodSettingsTitle,
            onPressed: () => context.push('/patient/food/settings'),
            icon: const Icon(Icons.settings_outlined),
          ),
        ],
      ),
      body: SafeArea(
        child: switch ((chips, today)) {
          (AsyncValue(value: final list?), AsyncValue(value: final day?)) =>
            _saved != null
                ? _SavedView(saved: _saved!, chips: list, today: day)
                : _form(context, list, day),
          (AsyncValue(:final error?), _) ||
          (_, AsyncValue(:final error?)) => ErrorView(
            message: errorMessage(l10n, error),
            onRetry: () {
              ref.invalidate(foodChipsProvider);
              ref.invalidate(foodTodayProvider);
            },
          ),
          _ => const LoadingView(),
        },
      ),
    );
  }

  Widget _form(BuildContext context, List<FoodChip> chips, FoodToday today) {
    final l10n = AppLocalizations.of(context);
    final lang = Localizations.localeOf(context).languageCode;
    _prefill(today);
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Text(
          l10n.foodCheckinHint(patientGender(ref)),
          style: const TextStyle(fontSize: 18),
        ),
        const SizedBox(height: 16),
        for (final chip in chips) ...[
          _ChoiceTile(
            key: Key('food-chip-${chip.key}'),
            label: chip.label(lang),
            examples: chip.examples(lang),
            selected: _chosen.contains(chip.key),
            onTap: () => _toggle(chip.key),
          ),
          if (chip.isOther && _chosen.contains(chip.key))
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: TextField(
                key: const Key('food-other-text'),
                controller: _other,
                maxLength: FoodRepository.otherTextMax,
                decoration: InputDecoration(labelText: l10n.foodOtherHint),
              ),
            ),
        ],
        _ChoiceTile(
          key: const Key('food-none'),
          label: l10n.foodNoneOfThese,
          selected: _none,
          onTap: _toggleNone,
        ),
        if (_error != null) ...[
          const SizedBox(height: 8),
          ErrorMessage(_error!),
        ],
        const SizedBox(height: 16),
        SubmitButton(
          key: const Key('food-save'),
          label: l10n.foodSave,
          busy: _busy,
          height: 56,
          onPressed: () => _save(chips),
        ),
      ],
    );
  }
}

class _ChoiceTile extends StatelessWidget {
  const _ChoiceTile({
    super.key,
    required this.label,
    required this.selected,
    required this.onTap,
    this.examples = '',
  });

  final String label;
  final String examples;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: 8),
    child: Material(
      color: selected ? AppColors.softSage : AppColors.white,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(
          color: selected ? AppColors.forestGreen : AppColors.softSage,
          width: 2,
        ),
      ),
      child: Semantics(
        checked: selected,
        child: InkWell(
          borderRadius: BorderRadius.circular(12),
          onTap: onTap,
          child: ConstrainedBox(
            constraints: const BoxConstraints(minHeight: 56),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
              child: Row(
                children: [
                  Icon(
                    selected ? Icons.check_box : Icons.check_box_outline_blank,
                    color: AppColors.forestGreen,
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Text(label, style: const TextStyle(fontSize: 18)),
                        if (examples.isNotEmpty)
                          Text(
                            examples,
                            style: Theme.of(context).textTheme.bodyMedium,
                          ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    ),
  );
}

class _SavedView extends StatelessWidget {
  const _SavedView({
    required this.saved,
    required this.chips,
    required this.today,
  });

  final FoodSaved saved;
  final List<FoodChip> chips;
  final FoodToday today;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final lang = Localizations.localeOf(context).languageCode;
    final names = {for (final c in chips) c.key: c.label(lang)};
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Text(
          l10n.foodSaved,
          key: const Key('food-saved'),
          style: Theme.of(context).textTheme.headlineSmall,
        ),
        for (final key in saved.noticeChipKeys)
          CalmLine(key: Key('food-calm-$key'), food: names[key] ?? key),
        // The one-time alcohol question, offered after the first answer until
        // it is answered or skipped.
        if (!today.alcoholAsked) ...[
          const SizedBox(height: 24),
          const AlcoholQuestion(key: Key('food-alcohol-once'), offered: true),
        ],
        const SizedBox(height: 24),
        SubmitButton(
          key: const Key('food-done'),
          label: l10n.foodDone,
          height: 56,
          onPressed: () => context.pop(),
        ),
      ],
    );
  }
}

/// The one-time, optional alcohol question (neutral wording, skippable,
/// changeable in the check-in settings).
class AlcoholQuestion extends ConsumerStatefulWidget {
  const AlcoholQuestion({super.key, this.offered = false, this.current});

  /// Shown once after a daily answer (with a heading saying it is optional).
  final bool offered;
  final String? current;

  @override
  ConsumerState<AlcoholQuestion> createState() => _AlcoholQuestionState();
}

class _AlcoholQuestionState extends ConsumerState<AlcoholQuestion> {
  bool _busy = false;
  String? _error;
  FoodSettings? _saved;

  Future<void> _answer(String value) async {
    final l10n = AppLocalizations.of(context);
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final saved = await ref.read(foodRepositoryProvider).saveAlcohol(value);
      ref.invalidate(foodSettingsProvider);
      ref.invalidate(foodTodayProvider);
      if (mounted) setState(() => _saved = saved);
    } catch (e) {
      if (mounted) setState(() => _error = errorMessage(l10n, e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final saved = _saved;
    if (saved != null) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(l10n.foodAnswerSaved, key: const Key('food-alcohol-saved')),
          if (saved.notice) const CalmLine(key: Key('food-calm-alcohol')),
        ],
      );
    }
    final current = widget.current;
    Widget option(String value, String label) => Padding(
      padding: const EdgeInsets.only(top: 8),
      child: ConstrainedBox(
        constraints: const BoxConstraints(minHeight: 56),
        child: OutlinedButton(
          key: Key('food-alcohol-$value'),
          style: current == value
              ? OutlinedButton.styleFrom(backgroundColor: AppColors.softSage)
              : null,
          onPressed: _busy ? null : () => _answer(value),
          child: Text(label, style: const TextStyle(fontSize: 18)),
        ),
      ),
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (widget.offered)
          Text(
            l10n.foodOneMoreQuestion,
            style: Theme.of(context).textTheme.titleMedium,
          ),
        const SizedBox(height: 8),
        Text(
          l10n.foodAlcoholQuestion(patientGender(ref)),
          style: const TextStyle(fontSize: 18),
        ),
        Text(l10n.foodAlcoholOptional),
        option('yes', l10n.foodAlcoholYes),
        option('no', l10n.foodAlcoholNo),
        option('prefer_not', l10n.foodAlcoholPreferNot),
        if (_error != null) ...[
          const SizedBox(height: 8),
          ErrorMessage(_error!),
        ],
      ],
    );
  }
}

class FoodSettingsScreen extends ConsumerWidget {
  const FoodSettingsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final settings = ref.watch(foodSettingsProvider);
    return Scaffold(
      appBar: AppBar(title: Text(l10n.foodSettingsTitle)),
      body: SafeArea(
        child: switch (settings) {
          AsyncValue(:final value?) => ListView(
            padding: const EdgeInsets.all(16),
            children: [AlcoholQuestion(current: value.alcohol)],
          ),
          AsyncValue(:final error?) => ErrorView(
            message: errorMessage(l10n, error),
            onRetry: () => ref.invalidate(foodSettingsProvider),
          ),
          _ => const LoadingView(),
        },
      ),
    );
  }
}
