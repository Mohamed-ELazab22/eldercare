import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/auth/session.dart';
import '../../l10n/app_localizations.dart';
import '../auth/auth_controller.dart';
import 'assistant_settings.dart';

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
      appBar: AppBar(title: Text(l10n.assistantSettingsTitle)),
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
