import 'package:eldercare/core/text/bidi.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

Future<Text> _pumpIn(
  WidgetTester tester,
  TextDirection screen,
  String value,
) async {
  await tester.pumpWidget(
    Directionality(textDirection: screen, child: UserText(value)),
  );
  return tester.widget<Text>(find.text(value));
}

void main() {
  testWidgets('English typed in the Arabic screen: own direction, right '
      'aligned', (tester) async {
    final text = await _pumpIn(tester, TextDirection.rtl, '5 mg, 1 tablet');
    expect(text.textDirection, TextDirection.ltr);
    expect(text.textAlign, TextAlign.right);
  });

  testWidgets('Arabic typed in the English screen: own direction, left '
      'aligned', (tester) async {
    final text = await _pumpIn(tester, TextDirection.ltr, 'قرص واحد بعد الأكل');
    expect(text.textDirection, TextDirection.rtl);
    expect(text.textAlign, TextAlign.left);
  });

  test('isolatedPart and ltrPart wrap the value in Unicode marks', () {
    expect(isolatedPart('Done'), '\u2068Done\u2069');
    expect(ltrPart('643 B'), '\u2066643 B\u2069');
  });
}
