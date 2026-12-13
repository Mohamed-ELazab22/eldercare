import 'package:flutter/foundation.dart'
    show LicenseEntryWithLineBreaks, LicenseRegistry;
import 'package:flutter/services.dart' show rootBundle;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import 'app.dart';

void main() {
  registerFontLicence();
  runApp(const ProviderScope(child: ElderCareApp()));
}

/// Adds the Cairo font licence (OFL) to the app's licences page.
void registerFontLicence() {
  LicenseRegistry.addLicense(() async* {
    final text = await rootBundle.loadString('assets/fonts/cairo/OFL.txt');
    yield LicenseEntryWithLineBreaks(const ['Cairo font'], text);
  });
}
