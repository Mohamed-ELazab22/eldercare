import 'package:flutter_localizations/flutter_localizations.dart'
    show GlobalWidgetsLocalizations;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

import 'core/l10n/locale_provider.dart';
import 'core/auth/session.dart';
import 'core/routing/app_router.dart';
import 'core/theme/app_theme.dart';
import 'features/assistant/assistant_settings.dart';
import 'features/medications/notification_focus.dart';
import 'features/medications/reminder_sync.dart';
import 'features/rehab/rehab_models.dart' show isExerciseKey;
import 'l10n/app_localizations.dart';

/// One digit system in Arabic: Western digits (0-9), as in English.
///
/// Dosages, strengths and readings are typed or stored with Western digits
/// ("5 mg") and are never rewritten, while intl's Arabic dates and times used
/// Arabic-Indic digits ("١:٠٠"), so one card showed both. Must run before the
/// Material localizations load (they create their date formats then); called
/// at the top of [ElderCareApp.build], so tests go through it too.
void useLatinDigits() => DateFormat.useNativeDigitsByDefaultFor('ar', false);

class ElderCareApp extends ConsumerWidget {
  const ElderCareApp({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    useLatinDigits();
    // Keeps the phone's medication reminders in step with the server (M4).
    ref.watch(reminderSyncProvider);
    // A tapped medication notification always leads to Home, where the
    // dose it was for is shown at the top. A tapped exercise notification
    // (M12) opens My rehabilitation, which starts on today's exercises.
    ref.listen(focusedDoseProvider, (_, key) {
      if (key == null) return;
      final router = ref.read(routerProvider);
      if (isExerciseKey(key)) {
        ref.read(focusedDoseProvider.notifier).clear();
        router.go('${homePath(UserRole.patient)}/rehabilitation');
      } else {
        router.go(homePath(UserRole.patient));
      }
    });
    // M12: elderly mode, for every role (ADR-038).
    final elderly = ref.watch(
      assistantSettingsProvider.select((s) => s.elderlyMode),
    );
    return MaterialApp.router(
      onGenerateTitle: (context) => AppLocalizations.of(context).appTitle,
      theme: buildAppTheme(elderly: elderly),
      builder: (context, child) {
        final media = MediaQuery.of(context);
        // The phone's own size (as a factor; Android 14 may scale large
        // text less, so it is measured on body-size text).
        final phone = media.textScaler.scale(16) / 16;
        return MediaQuery(
          data: media.copyWith(
            textScaler: elderly
                ? TextScaler.linear(effectiveTextScale(phone, elderly: true))
                : media.textScaler,
          ),
          // M16: Cairo for Arabic, Inter for English. The language is known
          // only here, after the app has resolved it.
          child: Theme(
            data: buildAppTheme(
              elderly: elderly,
              languageCode: Localizations.localeOf(context).languageCode,
            ),
            child: child ?? const SizedBox.shrink(),
          ),
        );
      },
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
