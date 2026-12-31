import '../profile/patient_gender.dart';

import 'package:intl/intl.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/theme/app_colors.dart';
import '../../core/text/bidi.dart';
import '../../core/theme/app_spacing.dart';
import '../../l10n/app_localizations.dart';
import 'rehab_models.dart';

String referralStatusText(AppLocalizations l10n, ReferralStatus status) =>
    switch (status) {
      ReferralStatus.awaitingPatientConsent => l10n.referralStatusAwaiting,
      ReferralStatus.pending => l10n.referralStatusPending,
      ReferralStatus.accepted => l10n.referralStatusAccepted,
      ReferralStatus.rejected => l10n.referralStatusRejected,
      ReferralStatus.cancelled => l10n.referralStatusCancelled,
      ReferralStatus.completed => l10n.referralStatusCompleted,
    };

class ReferralStatusChip extends StatelessWidget {
  const ReferralStatusChip(this.status, {super.key});
  final ReferralStatus status;

  @override
  Widget build(BuildContext context) => Chip(
    label: Text(referralStatusText(AppLocalizations.of(context), status)),
    avatar: Icon(
      status.isOpen ? Icons.timelapse : Icons.check_circle_outline,
      size: 18,
    ),
  );
}

String exerciseDoseText(
  AppLocalizations l10n,
  int sets,
  int reps,
  int? holdSeconds,
) {
  final dose = l10n.exerciseDose(sets, reps);
  return holdSeconds == null
      ? dose
      : '$dose · ${l10n.exerciseHold(holdSeconds)}';
}

String occurrenceStatusText(AppLocalizations l10n, String status) =>
    switch (status) {
      'completed' => l10n.occurrenceDone,
      'skipped' => l10n.occurrenceNotDone,
      'due' => l10n.occurrenceDue,
      _ => l10n.occurrenceNotRecorded,
    };

String difficultyText(AppLocalizations l10n, Difficulty d) => switch (d) {
  Difficulty.easy => l10n.difficultyEasy,
  Difficulty.ok => l10n.difficultyOk,
  Difficulty.hard => l10n.difficultyHard,
};

/// One labelled block of referral text (reason, goals, precautions).
class LabelledText extends StatelessWidget {
  const LabelledText(this.label, this.text, {super.key});
  final String label;
  final String? text;

  @override
  Widget build(BuildContext context) {
    if (text == null || text!.isEmpty) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(label, style: Theme.of(context).textTheme.bodySmall),
          const SizedBox(height: 4),
          Text(
            isolatedPart(text!),
            style: Theme.of(context).textTheme.bodyLarge,
          ),
        ],
      ),
    );
  }
}

/// An occurrence with its status, pain and difficulty, and (for the patient,
/// while the answer window is open) Done / Not done buttons.
class OccurrenceTile extends StatelessWidget {
  const OccurrenceTile({
    super.key,
    required this.occurrence,
    this.onDone,
    this.onNotDone,
  });

  final ExerciseOccurrence occurrence;
  final VoidCallback? onDone;
  final VoidCallback? onNotDone;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final o = occurrence;
    final time = DateFormat.Md(l10n.localeName)
        .add_Hm()
        .format(o.scheduledAt.toLocal());
    final details = [
      exerciseDoseText(l10n, o.sets, o.repetitions, o.holdSeconds),
      occurrenceStatusText(l10n, o.status),
      if (o.painLevel != null) l10n.painLabel(o.painLevel!),
      if (o.difficulty != null) difficultyText(l10n, o.difficulty!),
    ].join(' · ');
    return Card(
      key: Key('occurrence-${o.exerciseId}-${o.scheduledAt.toIso8601String()}'),
      child: Padding(
        padding: AppSpace.card,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    '${isolatedPart(o.name)} · $time',
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                ),
                if (o.highPain)
                  Chip(
                    key: const Key('high-pain'),
                    backgroundColor: AppColors.alert,
                    label: Text(
                      l10n.highPain,
                      style: const TextStyle(color: AppColors.surface),
                    ),
                  ),
              ],
            ),
            Text(details),
            if (o.notes != null) Text(isolatedPart(o.notes!)),
            if (onDone != null) ...[
              const SizedBox(height: 8),
              Row(
                children: [
                  Expanded(
                    child: ConstrainedBox(
                      constraints: const BoxConstraints(minHeight: 56),
                      child: FilledButton(
                        key: const Key('exercise-done'),
                        onPressed: onDone,
                        child: Text(l10n.exerciseDone),
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: ConstrainedBox(
                      constraints: const BoxConstraints(minHeight: 56),
                      child: OutlinedButton(
                        key: const Key('exercise-not-done'),
                        onPressed: onNotDone,
                        child: Text(l10n.exerciseNotDone),
                      ),
                    ),
                  ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }
}

/// After Done: optional pain (0–10) and difficulty. Returns null if closed.
Future<({int? pain, Difficulty? difficulty})?> askRatings(
  BuildContext context,
) => showDialog(context: context, builder: (_) => const _RatingsDialog());

class _RatingsDialog extends StatefulWidget {
  const _RatingsDialog();

  @override
  State<_RatingsDialog> createState() => _RatingsDialogState();
}

class _RatingsDialogState extends State<_RatingsDialog> {
  int? _pain;
  Difficulty? _difficulty;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return AlertDialog(
      title: Text(l10n.exerciseDone),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(l10n.ratingsOptional),
            const SizedBox(height: 12),
            Text(l10n.painQuestion),
            Slider(
              key: const Key('pain-slider'),
              value: (_pain ?? 0).toDouble(),
              max: 10,
              divisions: 10,
              label: '${_pain ?? 0}',
              onChanged: (v) => setState(() => _pain = v.round()),
            ),
            if (_pain != null) Text(l10n.painLabel(_pain!)),
            const SizedBox(height: 12),
            Text(l10n.difficultyQuestion),
            Wrap(
              spacing: 8,
              children: [
                for (final d in Difficulty.values)
                  ChoiceChip(
                    key: Key('difficulty-${d.name}'),
                    label: Text(difficultyText(l10n, d)),
                    selected: _difficulty == d,
                    onSelected: (on) =>
                        setState(() => _difficulty = on ? d : null),
                  ),
              ],
            ),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: Text(l10n.cancel),
        ),
        FilledButton(
          key: const Key('save-answer'),
          onPressed: () =>
              Navigator.of(context).pop((pain: _pain, difficulty: _difficulty)),
          child: Text(saveLabel(context)),
        ),
      ],
    );
  }
}

class ReportCard extends StatelessWidget {
  const ReportCard({super.key, required this.report, this.actions = const []});
  final Report report;
  final List<Widget> actions;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final date = DateFormat.yMMMd(l10n.localeName)
        .format(report.createdAt.toLocal());
    return Card(
      key: Key('report-${report.id}'),
      child: Padding(
        padding: AppSpace.card,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              '${report.reportType == 'final_report' ? l10n.finalReport : l10n.progressNote} · $date',
              style: Theme.of(context).textTheme.titleMedium,
            ),
            if (report.versionCount > 1)
              Text(l10n.reportVersions(report.versionCount)),
            const SizedBox(height: 4),
            Text(isolatedPart(report.summary)),
            if (report.observations != null) ...[
              const SizedBox(height: 4),
              Text(isolatedPart(report.observations!)),
            ],
            for (final c in report.comments)
              Padding(
                padding: const EdgeInsetsDirectional.only(start: 12, top: 8),
                child: Text(
                  '${isolatedPart(c.doctorName)}: ${isolatedPart(c.body)}',
                ),
              ),
            if (actions.isNotEmpty) Wrap(spacing: 8, children: actions),
          ],
        ),
      ),
    );
  }
}

/// A one-field text dialog (reject reason, comment, report). Returns the text,
/// or null if cancelled. With [optional] an empty field returns "".
Future<String?> askText(
  BuildContext context, {
  required String title,
  required String label,
  String? message,
  String? initial,
  bool optional = false,
  int maxLength = 500,
  int maxLines = 3,
}) => showDialog<String>(
  context: context,
  builder: (context) => _TextDialog(
    title: title,
    label: label,
    message: message,
    initial: initial,
    optional: optional,
    maxLength: maxLength,
    maxLines: maxLines,
  ),
);

class _TextDialog extends StatefulWidget {
  const _TextDialog({
    required this.title,
    required this.label,
    required this.message,
    required this.initial,
    required this.optional,
    required this.maxLength,
    required this.maxLines,
  });

  final String title;
  final String label;
  final String? message;
  final String? initial;
  final bool optional;
  final int maxLength;
  final int maxLines;

  @override
  State<_TextDialog> createState() => _TextDialogState();
}

class _TextDialogState extends State<_TextDialog> {
  late final _controller = TextEditingController(text: widget.initial);

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return AlertDialog(
      title: Text(widget.title),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (widget.message != null) ...[
              Text(widget.message!),
              const SizedBox(height: 8),
            ],
            TextField(
              key: const Key('dialog-text'),
              controller: _controller,
              maxLength: widget.maxLength,
              maxLines: widget.maxLines,
              decoration: InputDecoration(labelText: widget.label),
            ),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: Text(l10n.cancel),
        ),
        FilledButton(
          key: const Key('dialog-ok'),
          onPressed: () {
            final text = _controller.text.trim();
            if (text.isNotEmpty || widget.optional) {
              Navigator.of(context).pop(text);
            }
          },
          child: Text(saveLabel(context)),
        ),
      ],
    );
  }
}

Future<bool> confirm(
  BuildContext context,
  String message,
  String action,
) async =>
    await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        content: Text(message),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context).pop(false),
            child: Text(AppLocalizations.of(context).cancel),
          ),
          FilledButton(
            key: const Key('confirm-ok'),
            onPressed: () => Navigator.of(context).pop(true),
            child: Text(action),
          ),
        ],
      ),
    ) ??
    false;
