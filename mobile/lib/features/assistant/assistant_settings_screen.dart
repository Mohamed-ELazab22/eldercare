import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/auth/session.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../auth/auth_controller.dart';
import 'assistant_settings.dart';
import 'speech.dart';

/// "Assistant and display" (M12), reached from Profile, for every role.
/// The settings stay on this phone.
class AssistantSettingsScreen extends ConsumerWidget {
  const AssistantSettingsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final settings = ref.watch(assistantSettingsProvider);
    final notifier = ref.read(assistantSettingsProvider.notifier);
    final auth = ref.watch(authControllerProvider);
    final role = auth is SignedIn ? auth.user.role : UserRole.patient;
    final voiceOn = settings.voiceFor(role);

    return Scaffold(
      appBar: AppBar(title: AppBarTitle(l10n.assistantSettingsTitle)),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.symmetric(vertical: 16),
          children: [
            SwitchListTile(
              key: const Key('elderly-mode'),
              value: settings.elderlyMode,
              onChanged: (on) =>
                  notifier.update(settings.copyWith(elderlyMode: on)),
              title: Text(l10n.elderlyModeTitle),
              subtitle: Text(l10n.elderlyModeHint),
            ),
            const Divider(),
            SwitchListTile(
              key: const Key('assistant-voice'),
              value: voiceOn,
              onChanged: (on) =>
                  notifier.update(settings.copyWith(voiceOn: on)),
              title: Text(l10n.assistantVoiceTitle),
              subtitle: Text(l10n.assistantVoiceHint),
            ),
            SwitchListTile(
              key: const Key('say-names'),
              value: settings.sayNames,
              // Names show in the bubble too, so this works with the voice
              // off as well.
              onChanged: (on) =>
                  notifier.update(settings.copyWith(sayNames: on)),
              title: Text(l10n.sayNamesTitle),
              subtitle: Text(l10n.sayNamesHint),
            ),
            const _TestVoice(),
            // M13: the daily mind exercise card, patients only (ADR-039).
            if (role == UserRole.patient) ...[
              const Divider(),
              SwitchListTile(
                key: const Key('mind-games'),
                value: settings.mindGames,
                onChanged: (on) =>
                    notifier.update(settings.copyWith(mindGames: on)),
                title: Text(l10n.mindSettingsTitle),
                subtitle: Text(l10n.mindSettingsHint),
              ),
            ],
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 16, 16, 0),
              child: Text(
                l10n.assistantSettingsOnPhone,
                style: Theme.of(context).textTheme.bodySmall,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// "Test the voice": says a short sentence in the app's language and shows
/// whether the phone has an Arabic voice.
class _TestVoice extends ConsumerStatefulWidget {
  const _TestVoice();

  @override
  ConsumerState<_TestVoice> createState() => _TestVoiceState();
}

class _TestVoiceState extends ConsumerState<_TestVoice> {
  bool? _arabic;
  String? _problem;
  var _busy = false;

  Future<void> _test() async {
    final l10n = AppLocalizations.of(context);
    final speech = ref.read(speechAdapterProvider);
    final language = l10n.localeName;
    setState(() {
      _busy = true;
      _problem = null;
    });
    final arabic = await speech.hasVoice('ar');
    String? problem;
    if (language == 'ar' && !arabic) {
      problem = l10n.assistantNoArabicVoice;
    } else if (language == 'en' && !await speech.hasVoice('en')) {
      problem = l10n.assistantNoEnglishVoice;
    } else if (!await speech.speak(
      l10n.testVoiceSample,
      languageCode: language,
    )) {
      problem = l10n.assistantSpeechFailed;
    }
    if (!mounted) return;
    setState(() {
      _busy = false;
      _arabic = arabic;
      _problem = problem;
    });
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          OutlinedButton.icon(
            key: const Key('test-voice'),
            onPressed: _busy ? null : _test,
            icon: const Icon(Icons.volume_up_outlined),
            label: Text(l10n.testVoice),
          ),
          if (_arabic != null)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(
                _arabic! ? l10n.voiceArabicInstalled : l10n.voiceArabicMissing,
                key: const Key('arabic-voice-status'),
              ),
            ),
          if (_problem != null)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(_problem!, key: const Key('test-voice-problem')),
            ),
        ],
      ),
    );
  }
}
