import 'package:flutter/services.dart' show Clipboard, ClipboardData;
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

import '../../core/theme/app_colors.dart';
import '../../l10n/app_localizations.dart';
import 'care_models.dart';

/// Date and time in the app language, for example "15 December, 12:00 PM".
String formatDateTime(BuildContext context, DateTime time) {
  final locale = Localizations.localeOf(context).toLanguageTag();
  return DateFormat.MMMMd(locale).add_jm().format(time);
}

/// Four switches, one per scope, each with a sentence saying what it shares.
/// [onChanged] is null while saving, which disables every switch.
class ScopeSwitches extends StatelessWidget {
  const ScopeSwitches({
    super.key,
    required this.selected,
    required this.onChanged,
    this.keyPrefix = 'scope',
  });

  final Set<Scope> selected;
  final void Function(Scope scope, bool on)? onChanged;

  /// Keys are `keyPrefix-apiName`, for example 'scope-documents'.
  final String keyPrefix;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Column(
      children: [
        for (final scope in Scope.values)
          SwitchListTile(
            key: Key('$keyPrefix-${scope.apiName}'),
            contentPadding: EdgeInsets.zero,
            value: selected.contains(scope),
            onChanged: onChanged == null ? null : (on) => onChanged!(scope, on),
            title: Text(scopeLabel(l10n, scope)),
            subtitle: Text(scopeDescription(l10n, scope)),
          ),
      ],
    );
  }
}

/// The granted scopes as labelled chips, or "Nothing shared".
class ScopeChips extends StatelessWidget {
  const ScopeChips(this.scopes, {super.key});
  final List<Scope> scopes;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    if (scopes.isEmpty) {
      return Row(
        children: [
          const Icon(Icons.lock_outline, size: 20),
          const SizedBox(width: 8),
          Expanded(child: Text(l10n.nothingShared)),
        ],
      );
    }
    return Wrap(
      spacing: 8,
      runSpacing: 8,
      children: [
        for (final scope in scopes)
          Chip(
            avatar: const Icon(Icons.check, color: AppColors.forestGreen),
            label: Text(scopeLabel(l10n, scope)),
          ),
      ],
    );
  }
}

/// A newly created code, large and easy to read out, with a copy button.
class CodeCard extends StatelessWidget {
  const CodeCard(this.invitation, {super.key});
  final Invitation invitation;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Card(
      key: const Key('code-card'),
      color: AppColors.softSage,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          children: [
            Text(l10n.yourCode, style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 8),
            // Codes are Latin letters and digits: always left to right.
            Directionality(
              textDirection: TextDirection.ltr,
              child: SelectableText(
                invitation.code,
                key: const Key('created-code'),
                style: Theme.of(context).textTheme.headlineMedium
                    ?.copyWith(letterSpacing: 4, fontWeight: FontWeight.w700),
              ),
            ),
            const SizedBox(height: 8),
            Text(
              l10n.codeValidUntil(
                formatDateTime(context, invitation.expiresAt),
              ),
            ),
            const SizedBox(height: 12),
            OutlinedButton.icon(
              key: const Key('copy-code'),
              onPressed: () async {
                await Clipboard.setData(ClipboardData(text: invitation.code));
                if (!context.mounted) return;
                ScaffoldMessenger.of(context)
                    .showSnackBar(SnackBar(content: Text(l10n.codeCopied)));
              },
              icon: const Icon(Icons.copy),
              label: Text(l10n.copyCode),
            ),
          ],
        ),
      ),
    );
  }
}

/// Asks before a step that cannot be undone. Returns true when confirmed.
Future<bool> confirmAction(
  BuildContext context, {
  required String message,
  required String confirmLabel,
  required String confirmKey,
}) async {
  final l10n = AppLocalizations.of(context);
  final confirmed = await showDialog<bool>(
    context: context,
    builder: (context) => AlertDialog(
      content: Text(message),
      actions: [
        TextButton(
          key: const Key('confirm-no'),
          onPressed: () => Navigator.of(context).pop(false),
          child: Text(l10n.keep),
        ),
        TextButton(
          key: Key(confirmKey),
          style: TextButton.styleFrom(foregroundColor: AppColors.statusError),
          onPressed: () => Navigator.of(context).pop(true),
          child: Text(confirmLabel),
        ),
      ],
    ),
  );
  return confirmed ?? false;
}
