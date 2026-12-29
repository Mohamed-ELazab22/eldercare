import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/theme/app_colors.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../care/care_widgets.dart' show confirmAction;
import 'instructions_models.dart';
import 'instructions_repository.dart';
import 'voice_recorder.dart';

/// The longest recording (FR-058); recording stops by itself here.
const maxRecordingSeconds = 5 * 60;

String _clock(int seconds) =>
    '${seconds ~/ 60}:${(seconds % 60).toString().padLeft(2, '0')}';

/// Records a voice instruction and uploads it (FR-058). Pops with the new
/// draft instruction's id, or null if the doctor left without sending.
class VoiceRecordScreen extends ConsumerStatefulWidget {
  const VoiceRecordScreen({
    super.key,
    required this.patientId,
    required this.recipient,
    this.referralId,
  });

  final String patientId;
  final InstructionRecipient recipient;
  final String? referralId;

  @override
  ConsumerState<VoiceRecordScreen> createState() => _VoiceRecordScreenState();
}

enum _RecordPhase { idle, recording, recorded }

class _VoiceRecordScreenState extends ConsumerState<VoiceRecordScreen> {
  // Made on the first tap on Record, so that just opening and closing the
  // screen never touches the microphone.
  VoiceRecorder? _made;
  VoiceRecorder get _recorder =>
      _made ??= ref.read(voiceRecorderFactoryProvider)();
  _RecordPhase _phase = _RecordPhase.idle;
  Timer? _ticker;
  int _seconds = 0;
  List<int>? _audio;
  bool _denied = false;
  bool _sending = false;
  Object? _error;

  @override
  void dispose() {
    _ticker?.cancel();
    // Only a recorder that was made needs closing. (Making one here would
    // read a provider while the screen is being removed, which Riverpod
    // refuses.)
    final recorder = _made;
    if (recorder != null && _phase == _RecordPhase.recording) {
      recorder.cancel().whenComplete(recorder.dispose);
    } else {
      recorder?.dispose();
    }
    super.dispose();
  }

  Future<void> _start() async {
    try {
      if (!await _recorder.hasPermission()) {
        if (mounted) setState(() => _denied = true);
        return;
      }
      await _recorder.start();
    } catch (e) {
      // The microphone could not be opened (for example in use elsewhere).
      if (mounted) setState(() => _error = e);
      return;
    }
    if (!mounted) return;
    setState(() {
      _denied = false;
      _error = null;
      _audio = null;
      _seconds = 0;
      _phase = _RecordPhase.recording;
    });
    _ticker = Timer.periodic(const Duration(seconds: 1), (_) {
      setState(() => _seconds++);
      if (_seconds >= maxRecordingSeconds) _stop();
    });
  }

  Future<void> _stop() async {
    _ticker?.cancel();
    final audio = await _recorder.stop();
    if (!mounted) return;
    setState(() {
      _audio = audio;
      _phase = audio == null || audio.isEmpty
          ? _RecordPhase.idle
          : _RecordPhase.recorded;
    });
  }

  Future<void> _send() async {
    setState(() {
      _sending = true;
      _error = null;
    });
    try {
      final id = await ref
          .read(instructionsRepositoryProvider)
          .uploadVoice(
            widget.patientId,
            recipient: widget.recipient,
            referralId: widget.referralId,
            audio: _audio!,
            durationSeconds: _seconds.clamp(1, maxRecordingSeconds),
          );
      if (mounted) Navigator.of(context).pop(id);
    } catch (e) {
      if (mounted) setState(() => _error = e);
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final theme = Theme.of(context).textTheme;
    final recording = _phase == _RecordPhase.recording;
    return Scaffold(
      appBar: AppBar(title: Text(l10n.voiceTitle)),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Text(
              widget.recipient == InstructionRecipient.patient
                  ? l10n.recipientPatient
                  : l10n.recipientPhysiotherapist,
              style: theme.titleMedium,
            ),
            const SizedBox(height: 8),
            Text(l10n.voiceNoNameHint, style: theme.bodyLarge),
            const SizedBox(height: 32),
            Center(
              child: SizedBox.square(
                dimension: 96,
                child: FilledButton(
                  key: Key(recording ? 'voice-stop' : 'voice-start'),
                  style: FilledButton.styleFrom(
                    shape: const CircleBorder(),
                    backgroundColor: recording ? AppColors.statusError : null,
                  ),
                  onPressed: _sending ? null : (recording ? _stop : _start),
                  child: Icon(
                    recording ? Icons.stop : Icons.mic,
                    size: 40,
                    semanticLabel: recording ? l10n.voiceStop : l10n.voiceStart,
                  ),
                ),
              ),
            ),
            const SizedBox(height: 16),
            Center(
              child: Text(
                switch (_phase) {
                  _RecordPhase.idle => l10n.voiceStart,
                  _RecordPhase.recording => l10n.voiceRecording(
                    _clock(_seconds),
                  ),
                  _RecordPhase.recorded => l10n.voiceRecorded(_clock(_seconds)),
                },
                key: const Key('voice-phase'),
                style: theme.titleMedium,
              ),
            ),
            if (_denied) ...[
              const SizedBox(height: 16),
              ErrorMessage(l10n.voiceMicDenied),
            ],
            if (_error != null) ...[
              const SizedBox(height: 16),
              ErrorMessage(errorMessage(l10n, _error!)),
            ],
            if (_phase == _RecordPhase.recorded) ...[
              const SizedBox(height: 32),
              SubmitButton(
                key: const Key('voice-send'),
                label: l10n.voiceSend,
                busy: _sending,
                onPressed: _send,
              ),
              const SizedBox(height: 8),
              SizedBox(
                height: 48,
                child: OutlinedButton(
                  key: const Key('voice-again'),
                  onPressed: _sending ? null : _start,
                  child: Text(l10n.voiceRecordAgain),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

/// Opens the draft screen of a voice instruction; returns what the doctor
/// chose (null when they went back and left the draft for later).
Future<VoiceDraftOutcome?> openVoiceDraft(BuildContext context, String id) =>
    Navigator.of(context).push<VoiceDraftOutcome>(
      MaterialPageRoute(builder: (_) => VoiceDraftScreen(instructionId: id)),
    );

/// What the doctor chose on the draft screen.
enum VoiceDraftOutcome {
  /// Approved or rejected: the instruction is finished.
  done,

  /// The draft was rejected; record a new one.
  recordAgain,

  /// The draft was rejected; write a plain-text instruction instead.
  writePlain,
}

/// Follows the processing of a voice instruction (FR-060) and lets the doctor
/// review the AI draft: correct the transcript, edit the fields, approve or
/// reject (FR-061, FR-063); after a failure, retry, record again or write
/// plain text (FR-064). The draft is never shown to the recipient.
class VoiceDraftScreen extends ConsumerStatefulWidget {
  const VoiceDraftScreen({
    super.key,
    required this.instructionId,
    this.pollInterval = const Duration(seconds: 2),
  });

  final String instructionId;
  final Duration pollInterval;

  @override
  ConsumerState<VoiceDraftScreen> createState() => _VoiceDraftScreenState();
}

class _VoiceDraftScreenState extends ConsumerState<VoiceDraftScreen> {
  VoiceState? _voice;
  Instruction? _instruction;
  Object? _loadError;
  Object? _actionError;
  bool _busy = false;
  Timer? _poll;
  final _transcript = TextEditingController();
  final _patientText = TextEditingController();
  final _rehabText = TextEditingController();
  final _goals = TextEditingController();
  final _precautions = TextEditingController();
  bool _tried = false;

  InstructionsRepository get _repo => ref.read(instructionsRepositoryProvider);

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _poll?.cancel();
    for (final c in [
      _transcript,
      _patientText,
      _rehabText,
      _goals,
      _precautions,
    ]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _load() async {
    _poll?.cancel();
    try {
      final voice = await _repo.voiceState(widget.instructionId);
      Instruction? instruction;
      if (voice.status == VoiceStatus.draftReady) {
        instruction = await _repo.get(widget.instructionId);
      }
      if (!mounted) return;
      setState(() {
        _loadError = null;
        _show(voice, instruction);
      });
      if (voice.status.inProgress) {
        _poll = Timer(widget.pollInterval, _load);
      }
    } catch (e) {
      if (mounted) setState(() => _loadError = e);
    }
  }

  /// Fills the editors when a (new) draft arrives.
  void _show(VoiceState voice, Instruction? instruction) {
    final newDraft =
        instruction != null &&
        (_voice?.status != VoiceStatus.draftReady || _instruction == null);
    _voice = voice;
    _instruction = instruction ?? _instruction;
    if (newDraft) {
      final d = instruction.draft?.content;
      _transcript.text = voice.transcript ?? '';
      _patientText.text = d?.patientInstructions ?? '';
      _rehabText.text = d?.rehabInstructions ?? '';
      _goals.text = d?.goals ?? '';
      _precautions.text = d?.precautions ?? '';
    }
  }

  InstructionContent get _content => InstructionContent(
    goals: _goals.text,
    patientInstructions: _patientText.text,
    rehabInstructions: _rehabText.text,
    precautions: _precautions.text,
  );

  Future<void> _act(Future<void> Function() action) async {
    setState(() {
      _busy = true;
      _actionError = null;
    });
    try {
      await action();
    } catch (e) {
      if (mounted) setState(() => _actionError = e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _restart(VoiceState voice) {
    setState(() {
      _voice = voice;
      _instruction = null;
    });
    _poll?.cancel();
    _poll = Timer(widget.pollInterval, _load);
  }

  Future<void> _retry() =>
      _act(() async => _restart(await _repo.retryVoice(widget.instructionId)));

  Future<void> _remake() async {
    final text = _transcript.text.trim();
    if (text.isEmpty) return;
    await _act(
      () async => _restart(await _repo.restructure(widget.instructionId, text)),
    );
  }

  Future<void> _saveDraft() async {
    setState(() => _tried = true);
    if (_content.isEmpty) return;
    await _act(() async {
      final saved = await _repo.saveDraft(widget.instructionId, _content);
      // The dose-and-time warning is checked against the saved draft.
      final voice = await _repo.voiceState(widget.instructionId);
      if (mounted) {
        setState(() {
          _instruction = saved;
          _voice = voice;
        });
      }
    });
  }

  Future<void> _approve() async {
    setState(() => _tried = true);
    if (_content.isEmpty) return;
    await _act(() async {
      await _repo.approve(widget.instructionId, _content);
      if (mounted) Navigator.of(context).pop(VoiceDraftOutcome.done);
    });
  }

  Future<void> _reject(VoiceDraftOutcome then) async {
    final l10n = AppLocalizations.of(context);
    if (then == VoiceDraftOutcome.done &&
        !await confirmAction(
          context,
          message: l10n.voiceRejectConfirm,
          confirmLabel: l10n.voiceReject,
          confirmKey: 'confirm-reject-draft',
        )) {
      return;
    }
    await _act(() async {
      await _repo.reject(widget.instructionId);
      if (mounted) Navigator.of(context).pop(then);
    });
  }

  String _failure(AppLocalizations l10n, VoiceState v) => switch (v.errorCode) {
    'no_speech' || 'audio_empty' => l10n.voiceFailedNoSpeech,
    'draft_empty' => l10n.voiceFailedDraftEmpty,
    'interrupted' => l10n.voiceFailedInterrupted,
    'asr_not_configured' => l10n.errorVoiceNotConfigured,
    'audio_too_long' => l10n.errorAudioTooLong,
    _ =>
      v.errorStage == 'structuring'
          ? l10n.voiceFailedDraft
          : l10n.voiceFailedSpeech,
  };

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

  Widget _outlined(String key, String label, VoidCallback? onPressed) =>
      Padding(
        padding: const EdgeInsets.only(top: 8),
        child: SizedBox(
          height: 48,
          child: OutlinedButton(
            key: Key(key),
            onPressed: _busy ? null : onPressed,
            child: Text(label),
          ),
        ),
      );

  List<Widget> _progress(AppLocalizations l10n, VoiceState v) => [
    const SizedBox(height: 24),
    const Center(child: CircularProgressIndicator()),
    const SizedBox(height: 16),
    Center(
      child: Text(
        switch (v.status) {
          VoiceStatus.transcribing => l10n.voiceStatusTranscribing,
          VoiceStatus.structuring => l10n.voiceStatusStructuring,
          _ => l10n.voiceStatusUploaded,
        },
        key: const Key('voice-status'),
        style: Theme.of(context).textTheme.titleMedium,
      ),
    ),
    const SizedBox(height: 8),
    Center(child: Text(l10n.voiceProcessingNote, textAlign: TextAlign.center)),
  ];

  List<Widget> _failed(AppLocalizations l10n, VoiceState v) => [
    ErrorMessage(_failure(l10n, v)),
    const SizedBox(height: 16),
    if (v.audioAvailable || v.errorStage == 'structuring')
      SubmitButton(
        key: const Key('voice-retry'),
        label: l10n.voiceRetry,
        busy: _busy,
        onPressed: _retry,
      ),
    _outlined(
      'voice-record-again',
      l10n.voiceRecordAgain,
      () => _reject(VoiceDraftOutcome.recordAgain),
    ),
    _outlined(
      'voice-write-plain',
      l10n.voiceWritePlain,
      () => _reject(VoiceDraftOutcome.writePlain),
    ),
  ];

  /// Numbers or dose times the draft may have dropped (from the server's
  /// word check). A warning only: it never blocks Approve and never changes
  /// the draft; the doctor decides.
  Widget _missingTerms(AppLocalizations l10n, List<String> terms) {
    final theme = Theme.of(context).textTheme;
    final arabic = Localizations.localeOf(context).languageCode == 'ar';
    return Container(
      key: const Key('voice-missing-terms'),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: AppColors.statusWarning.withValues(alpha: 0.15),
        border: Border.all(color: AppColors.statusWarning, width: 2),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Icon(Icons.warning_amber_rounded),
          const SizedBox(width: 8),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(l10n.voiceMissingTermsTitle, style: theme.titleSmall),
                const SizedBox(height: 4),
                Text(
                  l10n.voiceMissingTerms(
                    terms.map((t) => '«$t»').join(arabic ? '، ' : ', '),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  List<Widget> _draft(AppLocalizations l10n, VoiceState v) {
    final theme = Theme.of(context).textTheme;
    final toPhysio =
        _instruction?.recipient == InstructionRecipient.physiotherapist;
    return [
      Container(
        key: const Key('ai-draft-banner'),
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: AppColors.statusWarning.withValues(alpha: 0.15),
          border: Border.all(color: AppColors.statusWarning),
          borderRadius: BorderRadius.circular(8),
        ),
        child: Row(
          children: [
            const Icon(Icons.smart_toy_outlined),
            const SizedBox(width: 8),
            Expanded(
              child: Text(l10n.voiceAiDraftBanner, style: theme.titleSmall),
            ),
          ],
        ),
      ),
      if (v.missingTerms.isNotEmpty) ...[
        const SizedBox(height: 12),
        _missingTerms(l10n, v.missingTerms),
      ],
      const SizedBox(height: 16),
      Text(
        toPhysio ? l10n.recipientPhysiotherapist : l10n.recipientPatient,
        style: theme.titleMedium,
      ),
      const SizedBox(height: 16),
      Text(l10n.voiceTranscript, style: theme.titleMedium),
      if (v.transcriptEdited) Text(l10n.voiceTranscriptEdited),
      const SizedBox(height: 4),
      TextField(
        key: const Key('voice-transcript'),
        controller: _transcript,
        maxLength: 10000,
        minLines: 3,
        maxLines: 8,
      ),
      _outlined('voice-remake', l10n.voiceRemakeDraft, _remake),
      const SizedBox(height: 24),
      _field('draft-patient', _patientText, l10n.instructionForPatient),
      _field('draft-rehab', _rehabText, l10n.instructionForRehab),
      _field('draft-goals', _goals, l10n.instructionGoals),
      _field('draft-precautions', _precautions, l10n.instructionPrecautions),
      if (_tried && _content.isEmpty) ErrorMessage(l10n.instructionEmpty),
      const SizedBox(height: 12),
      SubmitButton(
        key: const Key('voice-approve'),
        label: l10n.voiceApprove,
        busy: _busy,
        onPressed: _approve,
      ),
      _outlined('voice-save-draft', l10n.voiceSaveDraft, _saveDraft),
      _outlined(
        'voice-reject',
        l10n.voiceReject,
        () => _reject(VoiceDraftOutcome.done),
      ),
    ];
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final v = _voice;
    return Scaffold(
      appBar: AppBar(title: Text(l10n.voiceTitle)),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            if (v == null && _loadError != null)
              ErrorView(
                message: errorMessage(l10n, _loadError!),
                onRetry: _load,
              )
            else if (v == null)
              const Center(child: CircularProgressIndicator())
            else ...[
              if (v.status.inProgress) ..._progress(l10n, v),
              if (v.status == VoiceStatus.failed) ..._failed(l10n, v),
              if (v.status == VoiceStatus.draftReady && _instruction != null)
                ..._draft(l10n, v),
            ],
            if (_actionError != null) ...[
              const SizedBox(height: 12),
              ErrorMessage(errorMessage(l10n, _actionError!)),
            ],
          ],
        ),
      ),
    );
  }
}
