import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/text/names.dart';
import '../../core/api/error_messages.dart';
import '../../core/auth/session.dart';
import '../../core/text/bidi.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../assistant/read_aloud.dart';
import '../auth/auth_controller.dart';
import '../rehab/rehab_models.dart';
import '../rehab/rehab_repository.dart';
import 'instructions_models.dart';
import 'instructions_repository.dart';
import 'voice_screens.dart';

/// One instruction: who it is from or to, its fields, and (for the author)
/// the version number and an Edit button.
class InstructionCard extends StatelessWidget {
  const InstructionCard({
    super.key,
    required this.instruction,
    required this.forAuthor,
    this.onRevise,
    this.onOpenDraft,
  });

  final Instruction instruction;
  final bool forAuthor;
  final VoidCallback? onRevise;

  /// For the author: opens a voice draft that is not approved yet.
  final VoidCallback? onOpenDraft;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final i = instruction;
    final v = i.current;
    final date = DateFormat.yMMMd(l10n.localeName)
        .format((v?.createdAt ?? i.updatedAt).toLocal());
    final heading = forAuthor
        ? (i.recipient == InstructionRecipient.patient
              ? l10n.recipientPatient
              : l10n.recipientPhysiotherapist)
        : l10n.instructionFrom(isolatedPart(doctorTitled(l10n, i.doctorName)));
    final theme = Theme.of(context).textTheme;
    Widget field(String label, String? text) => text == null || text.isEmpty
        ? const SizedBox.shrink()
        : Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(label, style: theme.bodySmall),
                Text(isolatedPart(text), style: theme.bodyLarge),
              ],
            ),
          );
    return Card(
      key: Key('instruction-${i.id}'),
      margin: const EdgeInsets.only(bottom: AppSpace.cardGap),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('$heading · $date', style: theme.titleMedium),
            if (forAuthor && v != null && v.number > 1)
              Text(l10n.instructionVersion(v.number)),
            if (!i.isDelivered)
              Text(
                i.status == 'draft'
                    ? l10n.instructionStatusDraft
                    : l10n.instructionStatusRejected,
              ),
            if (v != null) ...[
              field(l10n.instructionForPatient, v.content.patientInstructions),
              field(l10n.instructionForRehab, v.content.rehabInstructions),
              field(l10n.instructionGoals, v.content.goals),
              field(l10n.instructionPrecautions, v.content.precautions),
              // M12: the patient can have the approved text read aloud.
              if (!forAuthor && i.isDelivered)
                ReadAloudButton(
                  id: i.id,
                  parts: [
                    (
                      label: l10n.instructionForPatient,
                      text: v.content.patientInstructions ?? '',
                    ),
                    (label: l10n.instructionGoals, text: v.content.goals ?? ''),
                    (
                      label: l10n.instructionPrecautions,
                      text: v.content.precautions ?? '',
                    ),
                  ],
                ),
            ],
            if (onOpenDraft != null)
              Align(
                alignment: AlignmentDirectional.centerEnd,
                child: TextButton.icon(
                  key: Key('open-draft-${i.id}'),
                  onPressed: onOpenDraft,
                  icon: const Icon(Icons.smart_toy_outlined),
                  label: Text(l10n.voiceOpenDraft),
                ),
              ),
            if (onRevise != null)
              Align(
                alignment: AlignmentDirectional.centerEnd,
                child: TextButton.icon(
                  key: Key('revise-${i.id}'),
                  onPressed: onRevise,
                  icon: const Icon(Icons.edit_outlined),
                  label: Text(l10n.reviseInstruction),
                ),
              ),
          ],
        ),
      ),
    );
  }
}

/// A list of instructions with loading, error and empty states.
class InstructionList extends StatelessWidget {
  const InstructionList({
    super.key,
    required this.instructions,
    required this.onRetry,
    required this.forAuthor,
    this.onRevise,
    this.onOpenDraft,
  });

  final AsyncValue<List<Instruction>> instructions;
  final VoidCallback onRetry;
  final bool forAuthor;
  final void Function(Instruction)? onRevise;
  final void Function(Instruction)? onOpenDraft;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return switch (instructions) {
      AsyncValue(:final value?) => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (value.isEmpty)
            EmptyState(
              icon: Icons.description_outlined,
              message: l10n.noInstructions,
            ),
          for (final i in value)
            InstructionCard(
              instruction: i,
              forAuthor: forAuthor,
              onRevise: onRevise != null && i.isDelivered
                  ? () => onRevise!(i)
                  : null,
              onOpenDraft: onOpenDraft != null && i.isVoiceDraft
                  ? () => onOpenDraft!(i)
                  : null,
            ),
        ],
      ),
      AsyncValue(:final error?) => ErrorView(
        message: errorMessage(l10n, error),
        onRetry: onRetry,
      ),
      _ => const Padding(
        padding: EdgeInsets.all(24),
        child: Center(child: CircularProgressIndicator()),
      ),
    };
  }
}

/// The patient's delivered instructions (route /patient/instructions).
class MyInstructionsScreen extends ConsumerWidget {
  const MyInstructionsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final auth = ref.watch(authControllerProvider);
    if (auth is! SignedIn) return const SizedBox.shrink();
    final provider = patientInstructionsProvider(auth.user.id);
    return Scaffold(
      appBar: AppBar(title: AppBarTitle(l10n.myInstructions)),
      body: SafeArea(
        child: RefreshIndicator(
          onRefresh: () => ref.refresh(provider.future),
          child: ListView(
            padding: AppSpace.screen,
            children: [
              InstructionList(
                instructions: ref.watch(provider),
                onRetry: () => ref.invalidate(provider),
                forAuthor: false,
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// A doctor's instructions for one patient, with "New instruction".
class DoctorInstructionsScreen extends ConsumerWidget {
  const DoctorInstructionsScreen({
    super.key,
    required this.patientId,
    required this.rehabilitationShared,
  });

  final String patientId;

  /// With the rehabilitation scope the doctor can also write to the
  /// physiotherapist of an accepted referral.
  final bool rehabilitationShared;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final provider = patientInstructionsProvider(patientId);
    Future<void> open({Instruction? existing}) async {
      final saved = await Navigator.of(context).push<bool>(
        MaterialPageRoute(
          builder: (_) => InstructionFormScreen(
            patientId: patientId,
            existing: existing,
            rehabilitationShared: rehabilitationShared,
          ),
        ),
      );
      if (saved == true) ref.invalidate(provider);
    }

    Future<void> openDraft(Instruction i) async {
      final outcome = await openVoiceDraft(context, i.id);
      ref.invalidate(provider);
      if (outcome == VoiceDraftOutcome.recordAgain ||
          outcome == VoiceDraftOutcome.writePlain) {
        await open();
      }
    }

    return Scaffold(
      appBar: AppBar(title: AppBarTitle(l10n.instructionsTitle)),
      floatingActionButton: FloatingActionButton.extended(
        key: const Key('new-instruction'),
        onPressed: open,
        icon: const Icon(Icons.add),
        label: Text(l10n.newInstruction),
      ),
      body: SafeArea(
        child: RefreshIndicator(
          onRefresh: () => ref.refresh(provider.future),
          child: ListView(
            padding: AppSpace.screenAboveFab,
            children: [
              InstructionList(
                instructions: ref.watch(provider),
                onRetry: () => ref.invalidate(provider),
                forAuthor: true,
                onRevise: (i) => open(existing: i),
                onOpenDraft: openDraft,
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Instructions on a referral screen: the physiotherapist reads the ones
/// addressed to them; the referring doctor sees and writes their own.
class ReferralInstructions extends ConsumerWidget {
  const ReferralInstructions({
    super.key,
    required this.referral,
    required this.user,
  });

  final Referral referral;
  final AppUser user;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final isAuthorSide =
        user.role == UserRole.doctor && referral.doctor?.userId == user.id;
    final canWrite = isAuthorSide && referral.status == ReferralStatus.accepted;
    final provider = referralInstructionsProvider(referral.id);
    Future<void> open({Instruction? existing}) async {
      final saved = await Navigator.of(context).push<bool>(
        MaterialPageRoute(
          builder: (_) => InstructionFormScreen(
            patientId: referral.patient!.userId,
            existing: existing,
            rehabilitationShared: true,
            fixedReferral: referral,
          ),
        ),
      );
      if (saved == true) ref.invalidate(provider);
    }

    Future<void> openDraft(Instruction i) async {
      final outcome = await openVoiceDraft(context, i.id);
      ref.invalidate(provider);
      if (canWrite &&
          (outcome == VoiceDraftOutcome.recordAgain ||
              outcome == VoiceDraftOutcome.writePlain)) {
        await open();
      }
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.only(top: 16, bottom: 8),
          child: Text(
            l10n.instructionsTitle,
            style: Theme.of(context).textTheme.titleLarge,
          ),
        ),
        InstructionList(
          instructions: ref.watch(provider),
          onRetry: () => ref.invalidate(provider),
          forAuthor: isAuthorSide,
          onRevise: canWrite ? (i) => open(existing: i) : null,
          onOpenDraft: isAuthorSide ? openDraft : null,
        ),
        if (canWrite)
          SizedBox(
            height: 48,
            child: OutlinedButton.icon(
              key: const Key('write-instruction'),
              onPressed: open,
              icon: const Icon(Icons.edit_note),
              label: Text(l10n.newInstruction),
            ),
          ),
      ],
    );
  }
}

/// Write a plain-text instruction (FR-057), or a new version of a delivered
/// one (FR-062). Pops with true when saved.
class InstructionFormScreen extends ConsumerStatefulWidget {
  const InstructionFormScreen({
    super.key,
    required this.patientId,
    this.existing,
    this.rehabilitationShared = false,
    this.fixedReferral,
  });

  final String patientId;
  final Instruction? existing;
  final bool rehabilitationShared;

  /// Opened from a referral: the recipient is that referral's physiotherapist.
  final Referral? fixedReferral;

  @override
  ConsumerState<InstructionFormScreen> createState() =>
      _InstructionFormScreenState();
}

class _InstructionFormScreenState extends ConsumerState<InstructionFormScreen> {
  late final InstructionContent? _old = widget.existing?.current?.content;
  late final _patientText = TextEditingController(
    text: _old?.patientInstructions,
  );
  late final _rehabText = TextEditingController(text: _old?.rehabInstructions);
  late final _goals = TextEditingController(text: _old?.goals);
  late final _precautions = TextEditingController(text: _old?.precautions);
  late InstructionRecipient _recipient =
      widget.existing?.recipient ??
      (widget.fixedReferral != null
          ? InstructionRecipient.physiotherapist
          : InstructionRecipient.patient);
  late String? _referralId =
      widget.existing?.referralId ?? widget.fixedReferral?.id;
  bool _saving = false;
  bool _tried = false;
  Object? _error;

  bool get _locked => widget.existing != null || widget.fixedReferral != null;

  @override
  void dispose() {
    for (final c in [_patientText, _rehabText, _goals, _precautions]) {
      c.dispose();
    }
    super.dispose();
  }

  InstructionContent get _content => InstructionContent(
    goals: _goals.text,
    patientInstructions: _patientText.text,
    rehabInstructions: _rehabText.text,
    precautions: _precautions.text,
  );

  Future<void> _save() async {
    setState(() => _tried = true);
    final content = _content;
    if (content.isEmpty) return;
    if (_recipient == InstructionRecipient.physiotherapist &&
        _referralId == null) {
      return;
    }
    setState(() {
      _saving = true;
      _error = null;
    });
    final repo = ref.read(instructionsRepositoryProvider);
    try {
      if (widget.existing != null) {
        await repo.revise(widget.existing!.id, content);
      } else {
        await repo.create(
          widget.patientId,
          recipient: _recipient,
          referralId: _recipient == InstructionRecipient.physiotherapist
              ? _referralId
              : null,
          content: content,
        );
      }
      if (mounted) Navigator.of(context).pop(true);
    } catch (e) {
      if (mounted) setState(() => _error = e);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  /// Record instead of typing (FR-058): record, follow the draft, and come
  /// back here only to record again or to write plain text.
  Future<void> _recordVoice() async {
    final toPhysio = _recipient == InstructionRecipient.physiotherapist;
    if (toPhysio && _referralId == null) {
      setState(() => _tried = true);
      return;
    }
    final navigator = Navigator.of(context);
    while (mounted) {
      final id = await navigator.push<String>(
        MaterialPageRoute(
          builder: (_) => VoiceRecordScreen(
            patientId: widget.patientId,
            recipient: _recipient,
            referralId: toPhysio ? _referralId : null,
          ),
        ),
      );
      if (id == null || !mounted) return;
      final outcome = await openVoiceDraft(context, id);
      if (!mounted) return;
      if (outcome == VoiceDraftOutcome.recordAgain) continue;
      if (outcome == VoiceDraftOutcome.writePlain) return;
      // Approved, rejected, or left for later (the draft stays in the list).
      navigator.pop(true);
      return;
    }
  }

  Widget _field(String key, TextEditingController c, String label) => Padding(
    padding: const EdgeInsets.only(bottom: 8),
    child: TextField(
      key: Key(key),
      controller: c,
      maxLength: 4000,
      minLines: 2,
      maxLines: 6,
      decoration: InputDecoration(labelText: label),
    ),
  );

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final toPhysio = _recipient == InstructionRecipient.physiotherapist;
    final referrals = toPhysio && !_locked
        ? ref.watch(patientReferralsProvider(widget.patientId))
        : null;
    final accepted = referrals?.value
        ?.where((r) => r.status == ReferralStatus.accepted)
        .toList();
    final mainField = toPhysio
        ? _field('instruction-rehab', _rehabText, l10n.instructionForRehab)
        : _field(
            'instruction-patient',
            _patientText,
            l10n.instructionForPatient,
          );
    return Scaffold(
      appBar: AppBar(
        title: AppBarTitle(
          widget.existing == null
              ? l10n.newInstruction
              : l10n.reviseInstruction,
        ),
      ),
      body: SafeArea(
        child: ListView(
          padding: AppSpace.screen,
          children: [
            if (!_locked && widget.rehabilitationShared) ...[
              SegmentedButton<InstructionRecipient>(
                segments: [
                  ButtonSegment(
                    value: InstructionRecipient.patient,
                    label: Text(l10n.recipientPatient),
                  ),
                  ButtonSegment(
                    value: InstructionRecipient.physiotherapist,
                    label: Text(l10n.recipientPhysiotherapist),
                  ),
                ],
                selected: {_recipient},
                onSelectionChanged: (s) => setState(() => _recipient = s.first),
              ),
              const SizedBox(height: 16),
            ] else
              Padding(
                padding: const EdgeInsets.only(bottom: 16),
                child: Text(
                  toPhysio
                      ? l10n.recipientPhysiotherapist
                      : l10n.recipientPatient,
                  style: Theme.of(context).textTheme.titleMedium,
                ),
              ),
            if (referrals != null)
              switch (referrals) {
                AsyncValue(:final error?) => ErrorMessage(
                  errorMessage(l10n, error),
                ),
                _ when accepted == null => const LinearProgressIndicator(),
                _ when accepted.isEmpty => Padding(
                  padding: const EdgeInsets.only(bottom: 16),
                  child: Text(l10n.noAcceptedReferral),
                ),
                _ => RadioGroup<String>(
                  groupValue: _referralId,
                  onChanged: (v) => setState(() => _referralId = v),
                  child: Column(
                    children: [
                      for (final r in accepted)
                        RadioListTile<String>(
                          key: Key('instruction-referral-${r.id}'),
                          value: r.id,
                          title: Text(
                            r.physiotherapist == null
                                ? l10n.rehabTitle
                                : isolatedPart(r.physiotherapist!.fullName),
                          ),
                          subtitle: r.reason == null
                              ? null
                              : Text(
                                  isolatedPart(r.reason!),
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                ),
                        ),
                    ],
                  ),
                ),
              },
            if (_tried && toPhysio && _referralId == null && !_locked)
              ErrorMessage(l10n.noAcceptedReferral),
            if (widget.existing != null) ...[
              Text(l10n.instructionReplacesNote),
              const SizedBox(height: 12),
            ],
            mainField,
            _field('instruction-goals', _goals, l10n.instructionGoals),
            _field(
              'instruction-precautions',
              _precautions,
              l10n.instructionPrecautions,
            ),
            if (_tried && _content.isEmpty) ErrorMessage(l10n.instructionEmpty),
            if (_error != null) ...[
              ErrorMessage(errorMessage(l10n, _error!)),
              const SizedBox(height: 12),
            ],
            const SizedBox(height: 12),
            SubmitButton(
              key: const Key('save-instruction'),
              label: l10n.sendInstruction,
              busy: _saving,
              onPressed: _save,
            ),
            if (widget.existing == null) ...[
              const SizedBox(height: 8),
              SizedBox(
                height: 48,
                child: OutlinedButton.icon(
                  key: const Key('record-instruction'),
                  onPressed: _saving ? null : _recordVoice,
                  icon: const Icon(Icons.mic_none),
                  label: Text(l10n.recordInstruction),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}
