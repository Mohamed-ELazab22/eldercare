import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/l10n/locale_provider.dart';
import '../../core/theme/app_colors.dart';
import '../../l10n/app_localizations.dart';
import 'health_repository.dart';

class HealthScreen extends ConsumerWidget {
  const HealthScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final status = ref.watch(healthStatusProvider);

    return Scaffold(
      appBar: AppBar(
        title: Text(l10n.appTitle),
        actions: [
          TextButton(
            key: const Key('language-switch'),
            style: TextButton.styleFrom(foregroundColor: AppColors.white),
            onPressed: () {
              final current = Localizations.localeOf(context).languageCode;
              ref
                  .read(localeProvider.notifier)
                  .setLocale(Locale(current == 'ar' ? 'en' : 'ar'));
            },
            child: Text(l10n.switchLanguage),
          ),
        ],
      ),
      body: Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Card(
            child: Padding(
              padding: const EdgeInsets.all(24),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    l10n.healthTitle,
                    style: Theme.of(context).textTheme.titleLarge,
                  ),
                  const SizedBox(height: 24),
                  status.when(
                    loading: () => _Checking(label: l10n.healthChecking),
                    // The repository never throws, but handle it anyway.
                    error: (_, _) => _StatusLine.unreachable(l10n),
                    data: (s) => switch (s) {
                      HealthOk(:final version) => _StatusLine(
                        icon: Icons.check_circle,
                        color: AppColors.statusOk,
                        text: l10n.healthOk,
                        detail: l10n.healthVersion(version),
                      ),
                      HealthDatabaseDown() => _StatusLine(
                        icon: Icons.warning_amber_rounded,
                        color: AppColors.statusWarning,
                        text: l10n.healthDatabaseDown,
                      ),
                      HealthUnreachable() => _StatusLine.unreachable(l10n),
                    },
                  ),
                  const SizedBox(height: 24),
                  FilledButton.icon(
                    onPressed: status.isLoading
                        ? null
                        : () => ref.invalidate(healthStatusProvider),
                    icon: const Icon(Icons.refresh),
                    label: Text(l10n.retry),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _Checking extends StatelessWidget {
  const _Checking({required this.label});
  final String label;

  @override
  Widget build(BuildContext context) {
    return Column(
      children: [
        const CircularProgressIndicator(),
        const SizedBox(height: 12),
        Text(label),
      ],
    );
  }
}

/// A status is always an icon + a word + a colour (never colour alone).
class _StatusLine extends StatelessWidget {
  const _StatusLine({
    required this.icon,
    required this.color,
    required this.text,
    this.detail,
  });

  _StatusLine.unreachable(AppLocalizations l10n)
    : this(
        icon: Icons.cloud_off,
        color: AppColors.statusError,
        text: l10n.healthUnreachable,
      );

  final IconData icon;
  final Color color;
  final String text;
  final String? detail;

  @override
  Widget build(BuildContext context) {
    return Column(
      children: [
        Icon(icon, color: color, size: 48),
        const SizedBox(height: 12),
        Text(
          text,
          textAlign: TextAlign.center,
          style: Theme.of(context).textTheme.titleMedium,
        ),
        if (detail != null) ...[const SizedBox(height: 8), Text(detail!)],
      ],
    );
  }
}
