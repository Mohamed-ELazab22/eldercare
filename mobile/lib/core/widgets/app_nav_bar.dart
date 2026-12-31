import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../features/auth/auth_controller.dart';
import '../../l10n/app_localizations.dart';
import '../auth/session.dart';
import '../theme/app_colors.dart';

/// One item of the bottom navigation bar.
class NavTab {
  const NavTab(this.path, this.icon, this.label);

  /// The screen the tab opens; the bar shows only on these screens.
  final String path;
  final IconData icon;
  final String Function(AppLocalizations) label;
}

/// The four tabs of each role (M16, Figma "Bottom navigation"; D2).
List<NavTab> navTabsFor(UserRole role) => switch (role) {
  UserRole.patient => [
    NavTab('/patient', Icons.home_outlined, (l) => l.homeTitle),
    NavTab(
      '/patient/medications',
      Icons.medication_outlined,
      (l) => l.navMyMedicines,
    ),
    NavTab(
      '/patient/rehabilitation',
      Icons.accessibility_new,
      (l) => l.navMyExercises,
    ),
    NavTab('/profile', Icons.person_outline, (l) => l.navProfile),
  ],
  UserRole.doctor => [
    NavTab('/doctor', Icons.home_outlined, (l) => l.homeTitle),
    NavTab('/doctor/patients', Icons.groups_outlined, (l) => l.navPatients),
    NavTab('/doctor/requests', Icons.inbox_outlined, (l) => l.navRequests),
    NavTab('/profile', Icons.person_outline, (l) => l.navProfile),
  ],
  UserRole.physiotherapist => [
    NavTab('/physiotherapist', Icons.home_outlined, (l) => l.homeTitle),
    NavTab(
      '/physiotherapist/patients',
      Icons.groups_outlined,
      (l) => l.navPatients,
    ),
    NavTab(
      '/physiotherapist/referrals',
      Icons.inbox_outlined,
      (l) => l.navRequests,
    ),
    NavTab('/profile', Icons.person_outline, (l) => l.navProfile),
  ],
};

/// The bottom navigation bar, for the `bottomNavigationBar` of a tab screen.
///
/// It shows only when the screen is one of the signed-in role's four tabs
/// (other screens open on top, with a back arrow). A tab replaces the
/// current screens with its own (`go`): Back from a tab leads to Home, never
/// to the tab that was open before.
///
/// Large text (D10): labels wrap to two lines; when even that cannot fit, the
/// items show icons only, and each keeps its name for screen readers and as a
/// tooltip.
class AppNavBar extends ConsumerWidget {
  const AppNavBar({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final auth = ref.watch(authControllerProvider);
    if (auth is! SignedIn) return const SizedBox.shrink();
    final tabs = navTabsFor(auth.user.role);
    final path = GoRouterState.of(context).uri.path;
    final current = tabs.indexWhere((t) => t.path == path);
    if (current < 0) return const SizedBox.shrink();

    final l10n = AppLocalizations.of(context);
    final iconsOnly = MediaQuery.textScalerOf(context).scale(10) > 18;
    return Material(
      key: const Key('app-nav-bar'),
      color: AppColors.surface,
      elevation: 8,
      shadowColor: Colors.black26,
      child: SafeArea(
        top: false,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 6),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              for (final (i, tab) in tabs.indexed)
                Expanded(
                  child: _NavItem(
                    key: Key('nav-${tab.path}'),
                    icon: tab.icon,
                    label: tab.label(l10n),
                    selected: i == current,
                    iconsOnly: iconsOnly,
                    onTap: i == current ? null : () => context.go(tab.path),
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

class _NavItem extends StatelessWidget {
  const _NavItem({
    super.key,
    required this.icon,
    required this.label,
    required this.selected,
    required this.iconsOnly,
    required this.onTap,
  });

  final IconData icon;
  final String label;
  final bool selected;
  final bool iconsOnly;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final color = selected ? AppColors.primary : AppColors.text;
    final item = Semantics(
      label: label,
      selected: selected,
      button: true,
      excludeSemantics: true,
      child: InkWell(
        borderRadius: BorderRadius.circular(18),
        onTap: onTap ?? () {},
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 64),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 2, vertical: 4),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                AnimatedContainer(
                  duration: const Duration(milliseconds: 150),
                  padding: const EdgeInsets.symmetric(
                    horizontal: 16,
                    vertical: 4,
                  ),
                  decoration: BoxDecoration(
                    color: selected ? AppColors.soft : Colors.transparent,
                    borderRadius: BorderRadius.circular(18),
                  ),
                  child: Icon(icon, size: 26, color: color),
                ),
                if (!iconsOnly) ...[
                  const SizedBox(height: 2),
                  Text(
                    label,
                    textAlign: TextAlign.center,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      fontSize: 14,
                      height: 1.2,
                      color: color,
                      fontWeight: selected
                          ? FontWeight.bold
                          : FontWeight.normal,
                    ),
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    );
    return iconsOnly ? Tooltip(message: label, child: item) : item;
  }
}
