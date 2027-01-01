import 'dart:io';

import 'package:eldercare/features/about/about_screen.dart';
import 'package:eldercare/main.dart';
import 'package:flutter/foundation.dart' show LicenseRegistry;
import 'package:flutter_test/flutter_test.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('About shows the version in pubspec.yaml', () {
    final line = File('pubspec.yaml')
        .readAsLinesSync()
        .firstWhere((l) => l.startsWith('version:'));
    expect(line.split(':').last.trim().split('+').first, appVersion);
  });

  test(
    'the licences page names DDInter 2.0, its licence and its terms',
    () async {
      registerFontLicence();
      final entries = await LicenseRegistry.licenses.toList();
      final ddinter = entries.where((e) => e.packages.contains('DDInter 2.0'));
      expect(ddinter, hasLength(1));
      final text = ddinter.single.paragraphs.map((p) => p.text).join(' ');
      expect(text, contains('CC BY-NC-SA 4.0'));
      expect(text, contains('does not necessarily mean no interactions exist'));
    },
  );
}
