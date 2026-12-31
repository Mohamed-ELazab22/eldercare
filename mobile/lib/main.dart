import 'package:flutter/foundation.dart'
    show LicenseEntryWithLineBreaks, LicenseRegistry;
import 'package:flutter/services.dart' show rootBundle;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import 'app.dart';
import 'core/l10n/language_store.dart';
import 'core/l10n/locale_provider.dart';
import 'features/assistant/assistant_settings.dart';

Future<void> main() async {
  // Needed before reading the phone's storage ahead of runApp.
  WidgetsFlutterBinding.ensureInitialized();
  registerFontLicence();
  final saved = await loadSavedLocale(SecureLanguageStore());
  final assistant = await SecureAssistantSettingsStore().read();
  runApp(
    ProviderScope(
      overrides: [
        savedLocaleProvider.overrideWithValue(saved),
        savedAssistantSettingsProvider.overrideWithValue(assistant),
      ],
      child: const ElderCareApp(),
    ),
  );
}

/// Adds the font licences (OFL) of Cairo and Inter to the app's licences page.
void registerFontLicence() {
  LicenseRegistry.addLicense(() async* {
    for (final (name, file) in const [
      ('Cairo font', 'assets/fonts/cairo/OFL.txt'),
      ('Inter font', 'assets/fonts/inter/OFL.txt'),
    ]) {
      final text = await rootBundle.loadString(file);
      yield LicenseEntryWithLineBreaks([name], text);
    }
  });
}
