import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../l10n/app_localizations.dart';
import '../assistant/assistant_settings.dart';
import '../profile/profile_models.dart';
import '../profile/profile_repository.dart';
import 'mind_repository.dart';

/// The patient's gender for the Egyptian Arabic forms (decision D4):
/// 'female' or 'male'; masculine when the profile has none.
String mindGender(WidgetRef ref) =>
    switch (ref.watch(myProfileProvider).value) {
      PatientProfile(gender: 'female') => 'female',
      _ => 'male',
    };

String _day(DateTime d) =>
    '${d.year}-${d.month.toString().padLeft(2, '0')}-'
    '${d.day.toString().padLeft(2, '0')}';

/// "Fancy a little game today?" on the patient's Home (M13, ADR-039).
///
/// Calm and skippable (decision D5): no notification, no reminder, no badge.
/// It is hidden when the patient turned it off, tapped "Not today", already
/// played everything today, or when today's state could not be loaded.
class MindCard extends ConsumerWidget {
  const MindCard({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final settings = ref.watch(assistantSettingsProvider);
    if (!settings.mindGames) return const SizedBox.shrink();
    final today = _day(ref.watch(mindClockProvider)());
    if (settings.mindSkippedDay == today) return const SizedBox.shrink();
    final state = ref.watch(mindTodayProvider).value;
    if (state == null || state.allDone) return const SizedBox.shrink();

    final l10n = AppLocalizations.of(context);
    final gender = mindGender(ref);
    return Card(
      key: const Key('mind-card'),
      margin: const EdgeInsets.only(bottom: 16),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                const Icon(Icons.extension_outlined),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    l10n.mindCardTitle(gender),
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Text(l10n.mindCardHint),
            const SizedBox(height: 12),
            ConstrainedBox(
              constraints: const BoxConstraints(minHeight: 56),
              child: FilledButton(
                key: const Key('mind-play'),
                onPressed: () => context.push('/patient/mind'),
                child: Text(
                  l10n.mindCardPlay,
                  style: const TextStyle(fontSize: 18),
                ),
              ),
            ),
            const SizedBox(height: 8),
            ConstrainedBox(
              constraints: const BoxConstraints(minHeight: 48),
              child: TextButton(
                key: const Key('mind-not-today'),
                onPressed: () => ref
                    .read(assistantSettingsProvider.notifier)
                    .update(settings.copyWith(mindSkippedDay: today)),
                child: Text(l10n.mindCardNotToday),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
