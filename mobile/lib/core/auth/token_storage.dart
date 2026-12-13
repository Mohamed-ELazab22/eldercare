import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import 'session.dart';

/// Keeps the session between app launches.
abstract class TokenStorage {
  Future<Session?> read();
  Future<void> save(Session session);
  Future<void> clear();
}

/// Stores tokens in the phone's secure storage (Android Keystore-backed
/// encryption, iOS Keychain), never in plain preferences or files.
class SecureTokenStorage implements TokenStorage {
  SecureTokenStorage([this._storage = const FlutterSecureStorage()]);

  final FlutterSecureStorage _storage;

  static const _accessKey = 'access_token';
  static const _refreshKey = 'refresh_token';
  static const _userKey = 'user';

  @override
  Future<Session?> read() async {
    try {
      final access = await _storage.read(key: _accessKey);
      final refresh = await _storage.read(key: _refreshKey);
      final user = await _storage.read(key: _userKey);
      if (access == null || refresh == null || user == null) return null;
      return Session(
        accessToken: access,
        refreshToken: refresh,
        user: AppUser.fromJson(jsonDecode(user) as Map<String, dynamic>),
      );
    } catch (_) {
      // Unreadable or old data (for example after restoring a backup on a new
      // phone): start signed out rather than crash.
      await clear();
      return null;
    }
  }

  @override
  Future<void> save(Session session) async {
    await _storage.write(key: _accessKey, value: session.accessToken);
    await _storage.write(key: _refreshKey, value: session.refreshToken);
    await _storage.write(key: _userKey, value: jsonEncode(session.user));
  }

  @override
  Future<void> clear() async {
    try {
      await _storage.delete(key: _accessKey);
      await _storage.delete(key: _refreshKey);
      await _storage.delete(key: _userKey);
    } catch (_) {
      // Nothing more we can do; the server-side tokens are revoked anyway.
    }
  }
}

final tokenStorageProvider = Provider<TokenStorage>(
  (ref) => SecureTokenStorage(),
);
