import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/text/bidi.dart';
import '../../core/theme/app_colors.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import 'dashboard_models.dart';
import 'dashboard_repository.dart';

/// The fixed, neutral sentence for one reason (FR-093), or null for a code
/// this version of the app does not know (it is then left out).
String? reasonText(AppLocalizations l10n, FollowUpReason r) => switch (r.code) {
  'taken_7d' => l10n.followUpReasonTaken7d(r.value),
  'taken_28d' => l10n.followUpReasonTaken28d(r.value),
  'skipped_7d' => l10n.followUpReasonSkipped7d(r.value),
  'answer_rate_7d' => l10n.followUpReasonAnswerRate(r.value),
  'evening_skip_28d' => l10n.followUpReasonEvening(r.value),
  'weekend_skip_28d' => l10n.followUpReasonWeekend(r.value),
  'delay_hours_7d' => l10n.followUpReasonDelay(r.value),
  'medicines_7d' => l10n.followUpReasonMedicines(r.value),
  'doses_per_day_7d' => l10n.followUpReasonDosesPerDay(r.value),
  'baseline_last_week' => l10n.followUpReasonBaseline(r.value),
  _ => null,
};

/// Doctor home: "May need a follow-up this week" (M14; FR-090–FR-094;
/// ADR-040). Higher or Moderate with up to 3 reasons, or "Not enough data"
/// for a patient with few answers; never a percentage or score. Hidden when
/// nobody is listed. Doctors only: the patient app has no such screen.
class FollowUpSection extends ConsumerWidget {
  const FollowUpSection({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    void retry() => ref.invalidate(doctorFollowUpProvider);
    return switch (ref.watch(doctorFollowUpProvider)) {
      AsyncValue(:final value?) =>
        value.patients.isEmpty
            ? const SizedBox.shrink()
            : _List(list: value, onChanged: retry),
      AsyncValue(:final error?) => ErrorView(
        message: errorMessage(l10n, error),
        onRetry: retry,
      ),
      _ => const SizedBox.shrink(),
    };
  }
}

class _List extends StatelessWidget {
  const _List({required this.list, required this.onChanged});

  final FollowUpList list;
  final VoidCallback onChanged;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final theme = Theme.of(context);
    return Card(
      key: const Key('follow-up'),
      margin: const EdgeInsets.only(bottom: 16),
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 8),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            ListTile(
              leading: const Icon(
                Icons.event_note,
                color: AppColors.statusWarning,
              ),
              title: Text(
                l10n.followUpTitle,
                style: theme.textTheme.titleMedium,
              ),
            ),
            for (final p in list.patients)
              ListTile(
                key: Key('follow-up-${p.patientId}'),
                minTileHeight: 64,
                title: Text(isolatedPart(p.fullName)),
                subtitle: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const SizedBox(height: 4),
                    _LevelChip(status: p.status),
                    if (p.status == 'not_enough_data')
                      Text(l10n.followUpAnswered(p.answered ?? 0, p.total ?? 0))
                    else
                      for (final r in p.reasons)
                        if (reasonText(l10n, r) case final text?)
                          Text('• $text'),
                  ],
                ),
                trailing: const Icon(Icons.chevron_right),
                onTap: () async {
                  await context.push('/doctor/patients/${p.patientId}');
                  onChanged();
                },
              ),
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
              child: Text(
                l10n.followUpNote,
                key: const Key('follow-up-note'),
                style: theme.textTheme.bodySmall,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Higher in the warning colour, Moderate as an outline, Not enough data in
/// grey. Never red and never a number (UI/UX, ADR-040).
class _LevelChip extends StatelessWidget {
  const _LevelChip({required this.status});

  final String status;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final (label, color, filled) = switch (status) {
      'higher' => (l10n.followUpHigher, AppColors.statusWarning, true),
      'moderate' => (l10n.followUpModerate, AppColors.statusWarning, false),
      _ => (l10n.followUpNotEnoughData, Colors.grey.shade700, false),
    };
    return Padding(
      padding: const EdgeInsets.only(bottom: 4),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 2),
        decoration: BoxDecoration(
          color: filled ? color.withValues(alpha: 0.15) : null,
          border: Border.all(color: color),
          borderRadius: BorderRadius.circular(12),
        ),
        child: Text(
          label,
          style: TextStyle(color: color, fontWeight: FontWeight.w600),
        ),
      ),
    );
  }
}
