import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/auth/session.dart';
import '../../l10n/app_localizations.dart';

/// The title of the sign-in and sign-up forms, with the chosen account type
/// ("as a patient") and a way back to the role choice (M16).
class AuthHeading extends StatelessWidget {
  const AuthHeading({super.key, required this.title, this.role, this.subtitle});

  final String title;

  /// The chosen account type, or null when the form was opened without one.
  final UserRole? role;

  /// Replaces "as a patient" (the sign-up shows "Patient account").
  final String? subtitle;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final text = Theme.of(context).textTheme;
    final line =
        subtitle ?? (role == null ? null : l10n.signInAs(role!.apiName));
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          title,
          style: text.headlineMedium?.copyWith(fontWeight: FontWeight.bold),
        ),
        Wrap(
          crossAxisAlignment: WrapCrossAlignment.center,
          spacing: 4,
          children: [
            if (line != null) Text(line, style: text.bodyLarge),
            TextButton(
              key: const Key('change-account-type'),
              style: TextButton.styleFrom(minimumSize: const Size(48, 48)),
              onPressed: () => context.go('/welcome'),
              child: Text(l10n.changeAccountType),
            ),
          ],
        ),
      ],
    );
  }
}
