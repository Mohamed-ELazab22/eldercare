import 'package:eldercare/features/auth/validators.dart';
import 'package:eldercare/l10n/app_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart' show Locale;

void main() {
  group('isEasyToGuess (same rules as the server)', () {
    for (final p in [
      '12345678', '87654321', '1234567890', '11111111', 'aaaaaaaa', //
      'abababab', '123123123', '12341234', 'abcdefgh', 'qwertyui',
      'asdfghjkl', 'password', 'Password', 'PASSWORD1', 'qwerty123',
      'iloveyou', ' 12345678 ',
    ]) {
      test('refuses "$p"', () => expect(isEasyToGuess(p), isTrue));
    }
    for (final p in [
      'my-password-7', 'new-password-1', '12345679', 'k9-tx7qa', //
      'سر-حلو-جدا', '1357913579',
    ]) {
      test('accepts "$p"', () => expect(isEasyToGuess(p), isFalse));
    }
  });

  test('the Arabic message for an easy password', () {
    final ar = lookupAppLocalizations(const Locale('ar'));
    expect(
      validateNewPassword(ar, '11111111'),
      'كلمة السر دي سهلة التخمين، جرّب حاجة تانية',
    );
    expect(validateNewPassword(ar, 'shams-el-asr'), isNull);
  });
}
