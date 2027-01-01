import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart'
    show AppLifecycleListener, AppLifecycleState, WidgetsBinding;

import '../auth/auth_controller.dart';
import 'assistant_settings.dart';
import 'speech.dart';

/// One thing the assistant says, for example "It's time for your medicine."
class AssistantMessage {
  const AssistantMessage({
    required this.id,
    required this.text,
    required this.languageCode,
  });

  /// The event it is about (for example `due:<time>`): each event is said
  /// once per app session.
  final String id;
  final String text;
  final String languageCode;
}

class AssistantState {
  const AssistantState({
    this.message,
    this.speaking = false,
    this.noVoice = false,
    this.failed = false,
  });

  /// The last message, shown in the bubble (null before the first one).
  final AssistantMessage? message;
  final bool speaking;

  /// The phone has no voice for the message's language: the text is shown
  /// with a note instead. Never read with another language's voice.
  final bool noVoice;

  /// The phone's engine reported an error: the text is shown with a note.
  final bool failed;
}

/// The spoken assistant (M12, ADR-038).
///
/// - Speaks only while the app is in the foreground; speech stops when it
///   goes to the background. Nothing is spoken from a notification or a
///   background task.
/// - Phone test of 2027-01-01: she speaks when the patient taps her
///   ([speakNow]). The only thing said untapped is her one-time
///   introduction ([announce]), and only with her voice on.
/// - With the voice off, the bubble still shows the text.
class AssistantController extends Notifier<AssistantState> {
  final _said = <String>{};
  final _queue = <AssistantMessage>[];
  var _busy = false;

  late SpeechAdapter _speech;

  @override
  AssistantState build() {
    _speech = ref.read(speechAdapterProvider);
    ref.listen(authControllerProvider, (previous, next) {
      if (next is! SignedIn) {
        _said.clear();
        _queue.clear();
        unawaited(_speech.stop());
        state = const AssistantState();
      }
    });
    final lifecycle = AppLifecycleListener(
      onHide: () => unawaited(stop()),
      onPause: () => unawaited(stop()),
    );
    ref.onDispose(lifecycle.dispose);
    final speech = _speech;
    ref.onDispose(() => unawaited(speech.stop()));
    return const AssistantState();
  }

  bool get _voiceOn {
    final auth = ref.read(authControllerProvider);
    if (auth is! SignedIn) return false;
    return ref.read(assistantSettingsProvider).voiceFor(auth.user.role);
  }

  static bool get _inForeground {
    final s = WidgetsBinding.instance.lifecycleState;
    return s == null || s == AppLifecycleState.resumed;
  }

  /// Shows and says [message], unless its event was already said in this
  /// session.
  void announce(AssistantMessage message) {
    if (!_said.add(message.id)) return;
    _queue.add(message);
    unawaited(_drain());
  }

  /// Shows and says [message] now, because the patient tapped Noor: said
  /// even with her voice switched off. Whatever she was saying stops first.
  Future<void> speakNow(AssistantMessage message) async {
    _queue.clear();
    if (state.speaking) await _speech.stop();
    if (!ref.mounted) return;
    state = AssistantState(message: message);
    await _say(message, force: true);
  }

  Future<void> stop() async {
    _queue.clear();
    await _speech.stop();
    if (ref.mounted && state.speaking) {
      state = AssistantState(message: state.message);
    }
  }

  Future<void> _drain() async {
    if (_busy) return;
    _busy = true;
    try {
      while (_queue.isNotEmpty && ref.mounted) {
        final message = _queue.removeAt(0);
        state = AssistantState(message: message);
        await _say(message);
      }
    } finally {
      _busy = false;
    }
  }

  /// [force]: the patient asked (tapped the bubble), so it is said even
  /// with the voice switched off.
  Future<void> _say(AssistantMessage message, {bool force = false}) async {
    if ((!_voiceOn && !force) || !_inForeground) return;
    if (!await _speech.hasVoice(message.languageCode)) {
      if (ref.mounted) {
        state = AssistantState(message: message, noVoice: true);
      }
      return;
    }
    if (!ref.mounted) return;
    state = AssistantState(message: message, speaking: true);
    final ok = await _speech.speak(
      message.text,
      languageCode: message.languageCode,
    );
    if (ref.mounted && identical(state.message, message)) {
      state = AssistantState(message: message, failed: !ok);
    }
  }
}

final assistantProvider = NotifierProvider<AssistantController, AssistantState>(
  AssistantController.new,
);
