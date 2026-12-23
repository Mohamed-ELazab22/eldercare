import 'dart:io';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:path_provider/path_provider.dart';
import 'package:record/record.dart';

/// Records the doctor's voice instruction as M4A (AAC) in the app's temporary
/// folder (FR-058). Behind this small interface so widget tests can use a
/// fake recorder instead of the microphone.
abstract class VoiceRecorder {
  /// Asks for the microphone permission if needed; false when refused.
  Future<bool> hasPermission();

  Future<void> start();

  /// Stops and returns the recording's bytes (null if nothing was recorded).
  /// The temporary file is deleted at once: only the upload keeps the audio.
  Future<List<int>?> stop();

  /// Stops and throws the recording away.
  Future<void> cancel();

  Future<void> dispose();
}

class DeviceVoiceRecorder implements VoiceRecorder {
  final _recorder = AudioRecorder();
  String? _path;

  @override
  Future<bool> hasPermission() => _recorder.hasPermission();

  @override
  Future<void> start() async {
    final dir = await getTemporaryDirectory();
    _path =
        '${dir.path}/instruction_${DateTime.now().millisecondsSinceEpoch}.m4a';
    // Mono 16 kHz is what the speech model reads; 64 kbit/s keeps five
    // minutes well under the 25 MB limit (about 2.4 MB).
    await _recorder.start(
      const RecordConfig(
        encoder: AudioEncoder.aacLc,
        sampleRate: 16000,
        numChannels: 1,
        bitRate: 64000,
      ),
      path: _path!,
    );
  }

  @override
  Future<List<int>?> stop() async {
    final path = await _recorder.stop() ?? _path;
    _path = null;
    if (path == null) return null;
    final file = File(path);
    if (!file.existsSync()) return null;
    final bytes = await file.readAsBytes();
    await file.delete();
    return bytes;
  }

  @override
  Future<void> cancel() async {
    await _recorder.cancel(); // also deletes the file
    _path = null;
  }

  @override
  Future<void> dispose() => _recorder.dispose();
}

/// Makes the recorder of one recording screen; the screen owns it and
/// disposes it when it closes. Tests override this with a fake recorder.
final voiceRecorderFactoryProvider = Provider<VoiceRecorder Function()>(
  (ref) => DeviceVoiceRecorder.new,
);
