import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api/api_error.dart';
import '../../core/api/error_messages.dart';
import '../../core/theme/app_colors.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../medications/medication_widgets.dart' show IconLine;
import '../records/record_widgets.dart' show requiredText;
import 'safety_models.dart';
import 'safety_repository.dart';
import 'safety_result_widgets.dart';

/// How the doctor left the Safety Check panel. Going back without a decision
/// gives null: the check stays undecided and nothing can be saved with it.
enum SafetyOutcome { saved, modified, cancelled }

/// The Safety Check panel (FR-039–FR-044): runs the check, shows the result,
/// records the doctor's decision and, on Proceed, saves.
///
/// The app never decides and never blocks (FR-046). The save itself is the
/// caller's [onProceed], which gets the proceeded check. When the server says
/// the check can no longer be used (`safety_check_stale`: older than 30
/// minutes, or the patient's medicines changed), a new check is run and the
/// doctor decides again on the new result.
class SafetyCheckScreen extends ConsumerStatefulWidget {
  const SafetyCheckScreen({
    super.key,
    required this.patientId,
    required this.medicine,
    required this.onProceed,
    this.linkMedicationId,
  });

  final String patientId;
  final MedicineChoice medicine;
  final Future<void> Function(SafetyCheck check) onProceed;

  /// Set when the check is for linking this free-text medication.
  final String? linkMedicationId;

  @override
  ConsumerState<SafetyCheckScreen> createState() => _SafetyCheckScreenState();
}

class _SafetyCheckScreenState extends ConsumerState<SafetyCheckScreen> {
  static const _cannotBeUsed = {
    'safety_check_stale',
    'safety_check_not_found',
    'safety_check_decided',
  };

  final _reason = TextEditingController();
  SafetyCheck? _check;
  Object? _runError;

  /// Why the decision or the save failed.
  Object? _actionError;
  String? _reasonError;
  bool _ranAgain = false;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _run();
  }

  @override
  void dispose() {
    _reason.dispose();
    super.dispose();
  }

  Future<void> _run() async {
    try {
      final check = await ref
          .read(safetyRepositoryProvider)
          .runCheck(
            widget.patientId,
            widget.medicine,
            linkMedicationId: widget.linkMedicationId,
          );
      if (mounted) setState(() => _check = check);
    } catch (e) {
      if (mounted) setState(() => _runError = e);
    }
  }

  void _retryRun() {
    setState(() => _runError = null);
    _run();
  }

  /// A new check instead of one that can no longer be used. The old reason
  /// was written for the old result, so it is cleared.
  Future<void> _runAgain() {
    _reason.clear();
    setState(() {
      _check = null;
      _ranAgain = true;
    });
    return _run();
  }

  Future<void> _decide(CheckDecision decision) async {
    final check = _check!;
    final l10n = AppLocalizations.of(context);
    final proceeding = decision == CheckDecision.proceeded;
    // After a failed save the decision is already recorded: only save again.
    final recorded = check.decision == CheckDecision.proceeded;
    final needsReason = proceeding && !recorded && check.reasonRequired;
    final reasonError = needsReason
        ? requiredText(l10n, _reason.text, 500)
        : null;
    setState(() {
      _reasonError = reasonError;
      _actionError = null;
      _busy = reasonError == null;
    });
    if (reasonError != null) return;

    try {
      var decided = check;
      if (!recorded) {
        decided = await ref
            .read(safetyRepositoryProvider)
            .decide(
              widget.patientId,
              check.id,
              decision,
              reason: needsReason ? _reason.text.trim() : null,
            );
        if (!mounted) return;
        setState(() => _check = decided);
      }
      if (proceeding) await widget.onProceed(decided);
      if (!mounted) return;
      Navigator.of(context).pop(switch (decision) {
        CheckDecision.modified => SafetyOutcome.modified,
        CheckDecision.cancelled => SafetyOutcome.cancelled,
        _ => SafetyOutcome.saved,
      });
    } catch (e) {
      if (!mounted) return;
      if (proceeding && e is ApiError && _cannotBeUsed.contains(e.code)) {
        await _runAgain();
      } else {
        setState(() => _actionError = e);
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final check = _check;
    return PopScope(
      canPop: !_busy, // not while a decision is being saved
      child: Scaffold(
        appBar: AppBar(title: AppBarTitle(l10n.safetyCheckTitle)),
        body: SafeArea(
          child: check != null
              ? _result(l10n, check)
              : _runError != null
              ? ErrorView(
                  message: errorMessage(l10n, _runError!),
                  onRetry: _retryRun,
                )
              : Center(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      const CircularProgressIndicator(),
                      const SizedBox(height: 16),
                      Text(l10n.safetyCheckRunning),
                    ],
                  ),
                ),
        ),
      ),
    );
  }

  Widget _result(AppLocalizations l10n, SafetyCheck check) {
    final recorded = check.decision == CheckDecision.proceeded;
    return ListView(
      // A new check opens at the top, where its status is.
      key: ValueKey(check.id),
      padding: const EdgeInsets.all(16),
      children: [
        if (_ranAgain)
          Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: IconLine(
              key: const Key('check-run-again'),
              icon: Icons.update,
              color: AppColors.warning,
              bold: true,
              text: l10n.checkRunAgain,
            ),
          ),
        ...safetyResult(context, check),
        const SizedBox(height: 24),
        if (check.reasonRequired && !recorded) ...[
          TextField(
            key: const Key('proceed-reason'),
            controller: _reason,
            minLines: 1,
            maxLines: 4,
            decoration: InputDecoration(
              labelText: l10n.proceedReasonLabel,
              helperText: l10n.proceedReasonHint,
              helperMaxLines: 4,
              errorText: _reasonError,
              errorMaxLines: 3,
            ),
          ),
          const SizedBox(height: 16),
        ],
        if (_actionError != null) ...[
          ErrorMessage(errorMessage(l10n, _actionError!)),
          const SizedBox(height: 16),
        ],
        if (recorded && !_busy) ...[
          IconLine(
            key: const Key('decision-recorded'),
            icon: Icons.info_outline,
            text: l10n.decisionSavedNotMedication,
          ),
          const SizedBox(height: 16),
        ],
        SubmitButton(
          key: const Key('decision-proceed'),
          label: recorded ? l10n.trySavingAgain : l10n.decisionProceed,
          busy: _busy,
          height: 56,
          onPressed: () => _decide(CheckDecision.proceeded),
        ),
        const SizedBox(height: 12),
        // A recorded decision is final, so then only "go back" is left.
        if (recorded)
          OutlinedButton(
            key: const Key('decision-go-back'),
            onPressed: _busy ? null : () => Navigator.of(context).pop(),
            child: Text(l10n.goBack),
          )
        else ...[
          OutlinedButton.icon(
            key: const Key('decision-modify'),
            onPressed: _busy ? null : () => _decide(CheckDecision.modified),
            icon: const Icon(Icons.edit_outlined),
            label: Text(l10n.decisionModify),
          ),
          const SizedBox(height: 12),
          OutlinedButton.icon(
            key: const Key('decision-cancel'),
            onPressed: _busy ? null : () => _decide(CheckDecision.cancelled),
            icon: const Icon(Icons.close),
            label: Text(l10n.decisionCancel),
          ),
        ],
      ],
    );
  }
}
