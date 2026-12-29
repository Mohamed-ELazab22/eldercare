import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_tts/flutter_tts.dart';

/// The phone's own text-to-speech, as the assistant and "Read aloud" need it
/// (M12, ADR-038). Nothing leaves the phone. [FlutterTtsSpeech] is the real
/// one; tests use a fake, so no test touches the phone.
abstract class SpeechAdapter {
  /// Whether the phone has a voice for [languageCode] ('ar' or 'en').
  Future<bool> hasVoice(String languageCode);

  /// Says [text] with the [languageCode] voice and returns when it is done
  /// (or stopped). False if the phone's engine reported an error.
  Future<bool> speak(String text, {required String languageCode});

  Future<void> stop();
}

/// About 0.4: a little slower than Android's default (0.5), for older
/// listeners.
const speechRate = 0.4;

/// The language of a piece of text: Arabic if it has any Arabic letter,
/// otherwise English. A doctor may write in English while the app is in
/// Arabic, so each part is read with the voice of its own language.
String languageOfText(String text) =>
    RegExp(r'[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]')
        .hasMatch(text)
    ? 'ar'
    : 'en';

/// Text-to-speech through `flutter_tts` (Android `TextToSpeech`).
class FlutterTtsSpeech implements SpeechAdapter {
  final _tts = FlutterTts();
  Future<void>? _ready;
  var _failed = false;

  Future<void> _init() => _ready ??= () async {
    // speak() then waits until the sentence has been said.
    await _tts.awaitSpeakCompletion(true);
    await _tts.setSpeechRate(speechRate);
    _tts.setErrorHandler((_) => _failed = true);
  }();

  static String _tag(String languageCode) =>
      languageCode == 'ar' ? 'ar' : 'en-US';

  /// The plugin answers 1 (or true) for yes.
  static bool _yes(Object? result) => result == 1 || result == true;

  @override
  Future<bool> hasVoice(String languageCode) async {
    try {
      await _init();
      // On Android this is false when the language's voice data is missing.
      return _yes(await _tts.isLanguageAvailable(_tag(languageCode)));
    } catch (_) {
      return false;
    }
  }

  @override
  Future<bool> speak(String text, {required String languageCode}) async {
    try {
      await _init();
      _failed = false;
      if (!_yes(await _tts.setLanguage(_tag(languageCode)))) return false;
      final result = await _tts.speak(text);
      return _yes(result) && !_failed;
    } catch (_) {
      return false;
    }
  }

  @override
  Future<void> stop() async {
    try {
      await _tts.stop();
    } catch (_) {
      // Nothing is being said.
    }
  }
}

final speechAdapterProvider = Provider<SpeechAdapter>(
  (ref) => FlutterTtsSpeech(),
);
