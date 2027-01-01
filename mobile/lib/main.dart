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

/// DDInter's licence and disclaimer, on the licences page (About keeps one
/// short line). CC BY-NC-SA 4.0 asks for the source and the licence.
const ddinterLicence =
    'Interaction data: DDInter 2.0 (https://ddinter2.scbdd.com), '
    'Computational Biology & Drug Design Group. Xiong et al., Nucleic Acids '
    'Research, 2024.\n\n'
    'Licence: Creative Commons Attribution-NonCommercial-ShareAlike 4.0 '
    'International (CC BY-NC-SA 4.0).\n\n'
    "DDInter's terms say: the absence of an interaction does not necessarily "
    'mean no interactions exist. DDInter does not cover every medicine or '
    'every pair, so ElderCare never reports a combination as safe.';

/// Adds the font licences (OFL) of Cairo and Inter, and DDInter's licence, to
/// the app's licences page.
void registerFontLicence() {
  LicenseRegistry.addLicense(() async* {
    yield const LicenseEntryWithLineBreaks(['DDInter 2.0'], ddinterLicence);
    for (final (name, file) in const [
      ('Cairo font', 'assets/fonts/cairo/OFL.txt'),
      ('Inter font', 'assets/fonts/inter/OFL.txt'),
    ]) {
      final text = await rootBundle.loadString(file);
      yield LicenseEntryWithLineBreaks([name], text);
    }
  });
}
