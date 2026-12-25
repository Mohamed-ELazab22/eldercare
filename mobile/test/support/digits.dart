import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

/// Every piece of text on screen that contains an Arabic-Indic digit (٠-٩).
/// The app uses Western digits in both languages (useLatinDigits in app.dart).
List<String> arabicIndicTexts(WidgetTester tester) {
  final digit = RegExp('[\u0660-\u0669\u06f0-\u06f9]');
  return [
    for (final w in tester.allWidgets)
      if (w is Text &&
          digit.hasMatch(w.data ?? w.textSpan?.toPlainText() ?? ''))
        w.data ?? w.textSpan!.toPlainText()
      else if (w is RichText && digit.hasMatch(w.text.toPlainText()))
        w.text.toPlainText(),
  ];
}
