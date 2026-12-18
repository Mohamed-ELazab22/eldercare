import 'package:flutter_localizations/flutter_localizations.dart'
    show GlobalWidgetsLocalizations;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import 'core/l10n/locale_provider.dart';
import 'core/auth/session.dart';
import 'core/routing/app_router.dart';
import 'core/theme/app_theme.dart';
import 'features/medications/notification_focus.dart';
import 'features/medications/reminder_sync.dart';
import 'l10n/app_localizations.dart';

class ElderCareApp extends ConsumerWidget {
  const ElderCareApp({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    // Keeps the phone's medication reminders in step with the server (M4).
    ref.watch(reminderSyncProvider);
    // A tapped medication notification always leads to Home, where the
    // dose it was for is shown at the top.
    ref.listen(focusedDoseProvider, (_, key) {
      if (key != null) {
        ref.read(routerProvider).go(homePath(UserRole.patient));
      }
    });
    return MaterialApp.router(
      onGenerateTitle: (context) => AppLocalizations.of(context).appTitle,
      theme: buildAppTheme(),
      routerConfig: ref.watch(routerProvider),
      // Arabic switches the whole layout to right-to-left automatically.
      locale: ref.watch(localeProvider),
      supportedLocales: supportedLocales,
      localizationsDelegates: const [
        AppLocalizations.delegate,
        // Material + Cupertino translations (date pickers, back button tooltips, ...).
        ...GlobalMaterialLocalizations.delegates,
        GlobalWidgetsLocalizations.delegate,
      ],
      debugShowCheckedModeBanner: false,
    );
  }
}
