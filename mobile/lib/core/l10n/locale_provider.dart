import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import 'language_store.dart';

const supportedLocales = [Locale('ar'), Locale('en')];

/// The language saved on the phone, read once in `main()` before the first
/// frame (reading storage is asynchronous, and the first frame must already
/// be in the right language). Null means none was saved.
final savedLocaleProvider = Provider<Locale?>((ref) => null);

/// The language chosen in the app. `null` means "follow the phone's language".
/// It starts from the language saved on the phone. Every change (the language
/// button, a patient's profile loading, editing the profile) is saved again.
class LocaleNotifier extends Notifier<Locale?> {
  @override
  Locale? build() => ref.read(savedLocaleProvider);

  void setLocale(Locale locale) {
    state = locale;
    // Not awaited: the screen changes at once; saving is best effort.
    ref.read(languageStoreProvider).save(locale.languageCode);
  }
}

final localeProvider = NotifierProvider<LocaleNotifier, Locale?>(
  LocaleNotifier.new,
);

/// Reads the saved language for [savedLocaleProvider].
Future<Locale?> loadSavedLocale(LanguageStore store) async {
  final code = await store.read();
  return code == null ? null : Locale(code);
}
