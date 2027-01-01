import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

/// Arabic-Indic (٠-٩) and Persian (۰-۹) digits.
final _easternDigit = RegExp('[\u0660-\u0669\u06f0-\u06f9]');

/// Files that only read digits typed on an Arabic keyboard (and turn them
/// into 0-9); they never show them.
const _inputParsers = {
  'lib/features/auth/register_screen.dart',
  'lib/features/auth/validators.dart',
  'lib/features/records/vitals_screen.dart',
};

/// The app shows Western digits (0-9) in Arabic too (PR #36, phone test of
/// 2027-01-01). Dates and times use them through useLatinDigits in app.dart;
/// these tests catch a digit typed straight into a string.
void main() {
  test('no Arabic UI string contains Arabic-Indic digits', () {
    final strings = jsonDecode(
      File('lib/l10n/app_ar.arb').readAsStringSync(),
    ) as Map<String, dynamic>;
    final offending = [
      for (final MapEntry(:key, :value) in strings.entries)
        if (!key.startsWith('@') &&
            value is String &&
            _easternDigit.hasMatch(value))
          '$key: $value',
    ];
    expect(offending, isEmpty);
  });

  test('no screen code contains Arabic-Indic digits', () {
    final offending = [
      for (final file in Directory('lib').listSync(recursive: true))
        if (file is File &&
            file.path.endsWith('.dart') &&
            // Generated from the .arb files, checked above.
            !file.path.contains('app_localizations') &&
            !_inputParsers.contains(file.path.replaceAll(r'\', '/')))
          for (final (i, line) in file.readAsLinesSync().indexed)
            // Comments may quote the old text.
            if (!line.trimLeft().startsWith('//') &&
                _easternDigit.hasMatch(line))
              '${file.path}:${i + 1}',
    ];
    expect(offending, isEmpty);
  });
}
