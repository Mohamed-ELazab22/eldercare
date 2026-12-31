import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/auth/session.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/theme/app_theme.dart';
import '../../core/widgets/brand.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import 'register_screen.dart' show roleName;

/// The role from a `?role=` link (`/login?role=doctor`), or null.
UserRole? roleFromQuery(Map<String, String> query) {
  final value = query['role'];
  for (final role in UserRole.values) {
    if (role.apiName == value) return role;
  }
  return null;
}

/// M16, the first screen when signed out: choose Patient, Doctor or
/// Physiotherapist, then sign in (or create an account) for that role.
///
/// The choice only decides which form opens and how it is worded. It grants
/// nothing: after sign-in the server's role decides which home opens.
class RoleChoiceScreen extends StatefulWidget {
  const RoleChoiceScreen({super.key});

  @override
  State<RoleChoiceScreen> createState() => _RoleChoiceScreenState();
}

class _RoleChoiceScreenState extends State<RoleChoiceScreen> {
  // Most people who open the app are patients, so the button always works.
  UserRole _role = UserRole.patient;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final text = Theme.of(context).textTheme;
    return Scaffold(
      appBar: AppBar(actions: const [LanguageSwitchButton()]),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.fromLTRB(AppSpace.xl, AppSpace.s, AppSpace.xl, AppSpace.xxl + AppSpace.s),
          children: [
            Center(
              // The long press on the name opens the server status screen:
              // a developer tool, kept off the patients' way (PR #37).
              child: BrandHeader(onLongPress: () => context.push('/status')),
            ),
            const SizedBox(height: 24),
            Text(
              l10n.welcomeTitle,
              style: text.headlineMedium?.copyWith(fontWeight: FontWeight.bold),
            ),
            const SizedBox(height: 4),
            Text(l10n.chooseAccountType, style: text.bodyLarge),
            const SizedBox(height: 20),
            for (final role in UserRole.values) ...[
              _RoleCard(
                role: role,
                selected: role == _role,
                onTap: () => setState(() => _role = role),
              ),
              const SizedBox(height: 12),
            ],
            const SizedBox(height: 12),
            SubmitButton(
              key: const Key('role-continue'),
              label: l10n.continueButton,
              busy: false,
              height: buttonHeight,
              onPressed: () => context.push('/login?role=${_role.apiName}'),
            ),
            const SizedBox(height: 8),
            TextButton(
              key: const Key('welcome-sign-in'),
              onPressed: () => context.push('/login'),
              child: Text(l10n.haveAccount, textAlign: TextAlign.center),
            ),
          ],
        ),
      ),
    );
  }
}

class _RoleCard extends StatelessWidget {
  const _RoleCard({
    required this.role,
    required this.selected,
    required this.onTap,
  });

  final UserRole role;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final (icon, hint) = switch (role) {
      UserRole.patient => (Icons.favorite_outline, l10n.rolePatientCardHint),
      UserRole.doctor => (
        Icons.medical_services_outlined,
        l10n.roleDoctorCardHint,
      ),
      UserRole.physiotherapist => (
        Icons.accessibility_new,
        l10n.rolePhysioCardHint,
      ),
    };
    final shape = RoundedRectangleBorder(
      borderRadius: BorderRadius.circular(AppRadius.card),
      side: BorderSide(
        color: selected ? AppColors.primary : AppColors.soft,
        width: 2,
      ),
    );
    return Semantics(
      selected: selected,
      inMutuallyExclusiveGroup: true,
      button: true,
      child: Material(
        key: Key('role-${role.apiName}'),
        color: selected ? AppColors.soft : AppColors.surface,
        elevation: selected ? 0 : 2,
        shadowColor: Colors.black26,
        shape: shape,
        child: InkWell(
          customBorder: shape,
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Row(
              children: [
                Container(
                  width: 56,
                  height: 56,
                  decoration: BoxDecoration(
                    color: selected ? AppColors.primary : AppColors.soft,
                    borderRadius: BorderRadius.circular(16),
                  ),
                  child: Icon(
                    icon,
                    size: 30,
                    color: selected ? AppColors.surface : AppColors.primary,
                  ),
                ),
                const SizedBox(width: 16),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        roleName(l10n, role),
                        style: Theme.of(context).textTheme.titleMedium
                            ?.copyWith(fontWeight: FontWeight.bold),
                      ),
                      Text(hint, style: Theme.of(context).textTheme.bodyMedium),
                    ],
                  ),
                ),
                if (selected)
                  const Icon(Icons.check_circle, color: AppColors.primary),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
