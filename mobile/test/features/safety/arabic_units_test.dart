import 'package:eldercare/features/safety/safety_widgets.dart';
import 'package:eldercare/l10n/app_localizations_ar.dart';
import 'package:eldercare/l10n/app_localizations_en.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('strength units are Arabic on Arabic screens; numbers stay', () {
    expect(strengthText('1000 mg', arabic: true), '1000 مجم');
    expect(strengthText('5 mg/160 mg', arabic: true), '5 مجم/160 مجم');
    expect(strengthText('100 IU/ml', arabic: true), '100 وحدة دولية/مل');
    expect(strengthText('667 g/l', arabic: true), '667 جم/لتر');
    expect(strengthText('50 mcg', arabic: true), '50 ميكروجرام');
    expect(strengthText('1000 mg', arabic: false), '1000 mg');
  });

  test(
    'catalog dosage forms in both languages; an unknown form as written',
    () {
      final ar = AppLocalizationsAr();
      final en = AppLocalizationsEn();
      expect(dosageFormLabel(ar, 'tablet'), 'قرص');
      expect(dosageFormLabel(ar, 'film-coated tablet'), 'قرص مغلّف');
      expect(
        dosageFormLabel(ar, 'prolonged-release tablet'),
        'قرص ممتد المفعول',
      );
      expect(dosageFormLabel(ar, 'capsule'), 'كبسولة');
      expect(dosageFormLabel(ar, 'prefilled syringe'), 'حقنة جاهزة');
      expect(dosageFormLabel(en, 'film-coated tablet'), 'film-coated tablet');
      expect(dosageFormLabel(ar, 'lozenge'), '\u2066lozenge\u2069');
    },
  );
}
