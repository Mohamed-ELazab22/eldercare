import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/theme/app_colors.dart';
import '../../l10n/app_localizations.dart';
import 'speech.dart';

/// One part of a text to read: a heading in the app's language, then the
/// part's own text in whatever language the doctor wrote it.
typedef ReadAloudPart = ({String label, String text});

/// "Read aloud" for an approved instruction the patient already sees (M12).
///
/// - Each piece is read with the voice of its own language.
/// - If a needed voice is missing, the button is disabled and a message says
///   why; the text stays on screen. If the phone's engine fails while
///   reading, a message says so. It never fails silently.
/// - "Stop" ends the reading; leaving the screen ends it too.
class ReadAloudButton extends ConsumerStatefulWidget {
  const ReadAloudButton({super.key, required this.id, required this.parts});

  /// Makes the keys unique when a screen has several.
  final String id;
  final List<ReadAloudPart> parts;

  @override
  ConsumerState<ReadAloudButton> createState() => _ReadAloudButtonState();
}

enum _Problem { noArabic, noEnglish, failed }

class _ReadAloudButtonState extends ConsumerState<ReadAloudButton> {
  late final SpeechAdapter _speech = ref.read(speechAdapterProvider);
  var _reading = false;
  var _checked = false;
  var _stopped = false;
  _Problem? _problem;

  /// The (text, language) pieces in reading order.
  List<(String, String)> _pieces(String appLanguage) => [
    for (final p in widget.parts)
      if (p.text.trim().isNotEmpty) ...[
        (p.label, appLanguage),
        (p.text, languageOfText(p.text)),
      ],
  ];

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    unawaited(_checkVoices());
  }

  /// Disables the button up front when a needed voice is missing.
  Future<void> _checkVoices() async {
    final language = AppLocalizations.of(context).localeName;
    final needed = {for (final (_, l) in _pieces(language)) l};
    _Problem? problem;
    for (final l in ['ar', 'en']) {
      if (needed.contains(l) && !await _speech.hasVoice(l)) {
        problem = l == 'ar' ? _Problem.noArabic : _Problem.noEnglish;
        break;
      }
    }
    if (!mounted) return;
    setState(() {
      _checked = true;
      if (_problem != _Problem.failed) _problem = problem;
    });
  }

  Future<void> _read() async {
    final language = AppLocalizations.of(context).localeName;
    setState(() {
      _reading = true;
      _stopped = false;
      _problem = null;
    });
    for (final (text, l) in _pieces(language)) {
      if (_stopped || !mounted) break;
      final ok = await _speech.speak(text, languageCode: l);
      if (!ok && !_stopped) {
        if (mounted) setState(() => _problem = _Problem.failed);
        break;
      }
    }
    if (mounted) setState(() => _reading = false);
  }

  Future<void> _stop() async {
    _stopped = true;
    await _speech.stop();
    if (mounted) setState(() => _reading = false);
  }

  @override
  void dispose() {
    if (_reading) {
      _stopped = true;
      unawaited(_speech.stop());
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final message = switch (_problem) {
      _Problem.noArabic => l10n.readAloudNoArabicVoice,
      _Problem.noEnglish => l10n.readAloudNoEnglishVoice,
      _Problem.failed => l10n.readAloudFailed,
      null => null,
    };
    final blocked =
        _problem == _Problem.noArabic || _problem == _Problem.noEnglish;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: _reading
              ? OutlinedButton.icon(
                  key: Key('read-aloud-stop-${widget.id}'),
                  onPressed: _stop,
                  icon: const Icon(Icons.stop),
                  label: Text(l10n.readAloudStop),
                )
              : OutlinedButton.icon(
                  key: Key('read-aloud-${widget.id}'),
                  onPressed: _checked && !blocked ? _read : null,
                  icon: const Icon(Icons.volume_up_outlined),
                  label: Text(l10n.readAloud),
                ),
        ),
        if (message != null)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Icon(Icons.info_outline, color: AppColors.statusWarning),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    message,
                    key: Key('read-aloud-message-${widget.id}'),
                  ),
                ),
              ],
            ),
          ),
      ],
    );
  }
}
