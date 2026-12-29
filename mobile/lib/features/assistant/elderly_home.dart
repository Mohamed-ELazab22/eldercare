import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../l10n/app_localizations.dart';
import '../auth/auth_controller.dart';
import '../instructions/instructions_repository.dart';
import '../instructions/instructions_screens.dart' show InstructionCard;
import 'assistant_settings.dart';

/// Elderly mode's patient Home shows the latest delivered instruction in
/// full (with Read aloud). Nothing is shown when there is none, or while it
/// loads or fails: the full list stays one tap away under "More".
class LatestInstruction extends ConsumerWidget {
  const LatestInstruction({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final auth = ref.watch(authControllerProvider);
    if (auth is! SignedIn) return const SizedBox.shrink();
    final list = ref.watch(patientInstructionsProvider(auth.user.id)).value;
    final delivered = [...?list?.where((i) => i.isDelivered)]
      ..sort((a, b) => b.updatedAt.compareTo(a.updatedAt));
    if (delivered.isEmpty) return const SizedBox.shrink();
    final l10n = AppLocalizations.of(context);
    return Column(
      key: const Key('latest-instruction'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 16),
        Semantics(
          header: true,
          child: Text(
            l10n.latestInstruction,
            style: Theme.of(context).textTheme.titleLarge,
          ),
        ),
        const SizedBox(height: 8),
        InstructionCard(instruction: delivered.first, forAuthor: false),
      ],
    );
  }
}

/// One large "More" button that shows the rest of the patient's Home
/// (elderly mode keeps few items on the first screen).
class MoreSection extends StatefulWidget {
  const MoreSection({super.key, required this.children});
  final List<Widget> children;

  @override
  State<MoreSection> createState() => _MoreSectionState();
}

class _MoreSectionState extends State<MoreSection> {
  var _open = false;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 24),
        OutlinedButton.icon(
          key: const Key('home-more'),
          onPressed: () => setState(() => _open = !_open),
          icon: Icon(_open ? Icons.expand_less : Icons.expand_more),
          label: Text(
            _open ? l10n.homeLess : l10n.homeMore,
            style: const TextStyle(fontSize: 18),
          ),
        ),
        if (_open) ...widget.children,
      ],
    );
  }
}

/// On the patient's first launch, asks once: "Would you like larger text?"
/// (older patients rarely look for a switch in the settings). Yes turns on
/// elderly mode; Not now (or closing) leaves it off. Either way it is not
/// asked again; the switch stays in Profile, Assistant and display.
class LargerTextQuestion extends ConsumerStatefulWidget {
  const LargerTextQuestion({super.key});

  @override
  ConsumerState<LargerTextQuestion> createState() => _LargerTextQuestionState();
}

class _LargerTextQuestionState extends ConsumerState<LargerTextQuestion> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => unawaited(_ask()));
  }

  Future<void> _ask() async {
    if (!mounted) return;
    final settings = ref.read(assistantSettingsProvider);
    if (settings.largerTextAsked || settings.elderlyMode) return;
    final notifier = ref.read(assistantSettingsProvider.notifier);
    // Recorded before asking, so it is asked only once even if the app is
    // closed with the question open.
    notifier.update(settings.copyWith(largerTextAsked: true));
    final yes = await showDialog<bool>(
      context: context,
      builder: (context) {
        final l10n = AppLocalizations.of(context);
        return AlertDialog(
          key: const Key('larger-text-question'),
          title: Text(l10n.largerTextQuestion),
          content: Text(l10n.largerTextExplain),
          actionsOverflowDirection: VerticalDirection.up,
          actions: [
            ConstrainedBox(
              constraints: const BoxConstraints(minHeight: 56),
              child: TextButton(
                key: const Key('larger-text-not-now'),
                onPressed: () => Navigator.of(context).pop(false),
                child: Text(l10n.largerTextNotNow),
              ),
            ),
            ConstrainedBox(
              constraints: const BoxConstraints(minHeight: 56),
              child: FilledButton(
                key: const Key('larger-text-yes'),
                onPressed: () => Navigator.of(context).pop(true),
                child: Text(l10n.largerTextYes),
              ),
            ),
          ],
        );
      },
    );
    if (yes == true) {
      notifier.update(
        ref.read(assistantSettingsProvider).copyWith(elderlyMode: true),
      );
    }
  }

  @override
  Widget build(BuildContext context) => const SizedBox.shrink();
}
