import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

const supportedLocales = [Locale('ar'), Locale('en')];

/// The language chosen in the app. `null` means "follow the phone's language".
/// (Saving the choice to the user profile comes in M1.)
class LocaleNotifier extends Notifier<Locale?> {
  @override
  Locale? build() => null;

  void setLocale(Locale locale) => state = locale;
}

final localeProvider = NotifierProvider<LocaleNotifier, Locale?>(
  LocaleNotifier.new,
);
