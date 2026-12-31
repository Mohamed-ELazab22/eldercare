import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/text/bidi.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../care/care_widgets.dart' show formatDateTime;
import '../rehab/referral_screen.dart';
import 'dashboard_repository.dart';

/// A titled group of dashboard rows.
class _Group extends StatelessWidget {
  const _Group({required this.title, required this.icon, required this.rows});

  final String title;
  final IconData icon;
  final List<Widget> rows;

  @override
  Widget build(BuildContext context) => Card(
    margin: const EdgeInsets.only(bottom: AppSpace.cardGap),
    child: Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          ListTile(
            leading: Icon(icon, color: AppColors.warning),
            title: Text(title, style: Theme.of(context).textTheme.titleMedium),
          ),
          ...rows,
        ],
      ),
    ),
  );
}

Widget _loadingOrError<T>(
  BuildContext context,
  AsyncValue<T> value,
  VoidCallback onRetry,
  Widget Function(T data) builder,
) {
  final l10n = AppLocalizations.of(context);
  return switch (value) {
    AsyncValue(:final value?) => builder(value),
    AsyncValue(:final error?) => ErrorView(
      message: errorMessage(l10n, error),
      onRetry: onRetry,
    ),
    _ => const Padding(padding: EdgeInsets.all(24), child: LoadingView()),
  };
}

/// Doctor home: patients with low adherence, then patients with doses not
/// answered yet today (FR-067; ADR-031). Only patients who share their
/// medications with this doctor are counted; the backend decides.
class DoctorDashboardSection extends ConsumerWidget {
  const DoctorDashboardSection({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    void retry() => ref.invalidate(doctorDashboardProvider);
    return _loadingOrError(context, ref.watch(doctorDashboardProvider), retry, (
      d,
    ) {
      Future<void> open(String patientId) async {
        await context.push('/doctor/patients/$patientId');
        retry();
      }

      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (d.lowAdherence.isEmpty && d.unansweredToday.isEmpty)
            EmptyState(
              key: const Key('dash-all-clear'),
              // No patients yet is not "done": a people icon; the check
              // is for "all clear" only.
              icon: d.patients == 0
                  ? Icons.groups_outlined
                  : Icons.check_circle_outline,
              message: d.patients == 0
                  ? l10n.doctorHomeEmpty
                  : l10n.dashDoctorAllClear,
            ),
          if (d.lowAdherence.isNotEmpty)
            _Group(
              title: l10n.dashLowAdherence,
              icon: Icons.trending_down,
              rows: [
                for (final p in d.lowAdherence)
                  ListTile(
                    key: Key('dash-low-${p.patientId}'),
                    minTileHeight: 64,
                    title: Text(isolatedPart(p.fullName)),
                    subtitle: Text(
                      '${l10n.dashTakenOfAnswered(p.taken, p.taken + p.skipped, p.takenPercent)}\n'
                      '${l10n.dashNotRecorded(p.notRecorded)}',
                    ),
                    isThreeLine: true,
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () => open(p.patientId),
                  ),
              ],
            ),
          if (d.unansweredToday.isNotEmpty)
            _Group(
              title: l10n.dashUnansweredToday,
              icon: Icons.schedule,
              rows: [
                for (final p in d.unansweredToday)
                  ListTile(
                    key: Key('dash-unanswered-${p.patientId}'),
                    minTileHeight: 64,
                    title: Text(isolatedPart(p.fullName)),
                    subtitle: Text(
                      l10n.dashUnansweredLine(
                        p.unanswered,
                        TimeOfDay.fromDateTime(p.earliestAt).format(context),
                      ),
                    ),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () => open(p.patientId),
                  ),
              ],
            ),
          if (d.notSharing > 0)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Text(
                l10n.dashNotSharing(d.notSharing),
                key: const Key('dash-not-sharing'),
                style: Theme.of(context).textTheme.bodySmall,
              ),
            ),
        ],
      );
    });
  }
}

/// Physiotherapist home: answers with high pain, then plans with no answers
/// for 3 days, for referrals they accepted (FR-068; ADR-031).
class PhysiotherapistDashboardSection extends ConsumerWidget {
  const PhysiotherapistDashboardSection({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    void retry() => ref.invalidate(physiotherapistDashboardProvider);
    return _loadingOrError(
      context,
      ref.watch(physiotherapistDashboardProvider),
      retry,
      (d) {
        Future<void> open(String referralId) async {
          await Navigator.of(context).push(
            MaterialPageRoute<void>(
              builder: (_) => ReferralScreen(referralId: referralId),
            ),
          );
          retry();
        }

        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (d.highPain.isEmpty && d.noAnswers.isEmpty)
              EmptyState(
                key: const Key('dash-all-clear'),
                icon: d.acceptedReferrals == 0
                    ? Icons.groups_outlined
                    : Icons.check_circle_outline,
                message: d.acceptedReferrals == 0
                    ? l10n.physiotherapistHomeEmpty
                    : l10n.dashPhysioAllClear,
              ),
            if (d.highPain.isNotEmpty)
              _Group(
                title: l10n.dashHighPain,
                icon: Icons.warning_amber_outlined,
                rows: [
                  for (final (i, a) in d.highPain.indexed)
                    ListTile(
                      key: Key('dash-pain-$i'),
                      minTileHeight: 64,
                      title: Text(isolatedPart(a.patientName)),
                      subtitle: Text(
                        '${l10n.dashPainLine(isolatedPart(a.exerciseName), a.painLevel)}\n'
                        '${formatDateTime(context, a.scheduledAt)}',
                      ),
                      isThreeLine: true,
                      trailing: const Icon(Icons.chevron_right),
                      onTap: () => open(a.referralId),
                    ),
                ],
              ),
            if (d.noAnswers.isNotEmpty)
              _Group(
                title: l10n.dashNoAnswers,
                icon: Icons.hourglass_empty,
                rows: [
                  for (final q in d.noAnswers)
                    ListTile(
                      key: Key('dash-quiet-${q.referralId}'),
                      minTileHeight: 64,
                      title: Text(isolatedPart(q.patientName)),
                      subtitle: Text(
                        '${isolatedPart(q.planTitle)}\n'
                        '${q.lastAnswerAt == null ? l10n.dashNoAnswerYet : l10n.dashLastAnswer(formatDateTime(context, q.lastAnswerAt!))}',
                      ),
                      isThreeLine: true,
                      trailing: const Icon(Icons.chevron_right),
                      onTap: () => open(q.referralId),
                    ),
                ],
              ),
          ],
        );
      },
    );
  }
}
