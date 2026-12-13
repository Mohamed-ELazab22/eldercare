import 'package:eldercare/core/theme/app_theme.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('theme uses the bundled Cairo font', () {
    expect(buildAppTheme().textTheme.bodyMedium?.fontFamily, appFontFamily);
    expect(appFontFamily, 'Cairo');
  });

  test('Cairo font files and their licence are bundled as assets', () async {
    for (final file in [
      'Cairo-Regular.ttf',
      'Cairo-SemiBold.ttf',
      'Cairo-Bold.ttf',
    ]) {
      final data = await rootBundle.load('assets/fonts/cairo/$file');
      expect(data.lengthInBytes, greaterThan(100000), reason: file);
    }
    final licence = await rootBundle.loadString('assets/fonts/cairo/OFL.txt');
    expect(licence, contains('SIL Open Font License, Version 1.1'));
  });
}
