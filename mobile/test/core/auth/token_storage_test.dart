import 'package:eldercare/core/auth/token_storage.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/fake_backend.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('saves, reads back and clears a session', () async {
    FlutterSecureStorage.setMockInitialValues({});
    final storage = SecureTokenStorage();

    await storage.save(session('access', 'refresh'));
    final read = await storage.read();

    expect(read?.accessToken, 'access');
    expect(read?.refreshToken, 'refresh');
    expect(read?.user.email, 'patient@example.test');

    await storage.clear();
    expect(await storage.read(), isNull);
  });

  test('unreadable saved data is cleared and treated as signed out', () async {
    FlutterSecureStorage.setMockInitialValues({
      'access_token': 'a',
      'refresh_token': 'r',
      'user': 'not json',
    });
    final storage = SecureTokenStorage();

    expect(await storage.read(), isNull);
    FlutterSecureStorage.setMockInitialValues({});
  });

  test('a partly saved session counts as none', () async {
    FlutterSecureStorage.setMockInitialValues({'access_token': 'a'});

    expect(await SecureTokenStorage().read(), isNull);
  });
}
