import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// Keeps the last chosen app language on the phone, so the app opens in that
/// language even when the server (and so the profile) cannot be reached.
/// When the profile loads, its language is applied and saved here again: the
/// profile stays the source of truth.
abstract class LanguageStore {
  /// The saved language code ('ar' or 'en'), or null if none is saved.
  Future<String?> read();

  Future<void> save(String languageCode);
}

/// Uses the secure storage the app already has for the session. A language
/// is not secret, but this avoids a second storage package. It is not removed
/// on logout: it is a setting of the phone, not of the user.
class SecureLanguageStore implements LanguageStore {
  SecureLanguageStore([this._storage = const FlutterSecureStorage()]);

  final FlutterSecureStorage _storage;

  static const _key = 'app_language';

  @override
  Future<String?> read() async {
    try {
      final code = await _storage
          .read(key: _key)
          .timeout(const Duration(seconds: 2));
      return isSupportedLanguage(code) ? code : null;
    } catch (_) {
      // Unreadable storage must never stop the app from starting: fall back
      // to the phone's language, as before.
      return null;
    }
  }

  @override
  Future<void> save(String languageCode) async {
    try {
      await _storage.write(key: _key, value: languageCode);
    } catch (_) {
      // Not saved: the app still works, it just will not remember the choice.
    }
  }
}

bool isSupportedLanguage(String? code) => code == 'ar' || code == 'en';

final languageStoreProvider = Provider<LanguageStore>(
  (ref) => SecureLanguageStore(),
);
