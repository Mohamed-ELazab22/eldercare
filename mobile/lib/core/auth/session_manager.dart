import 'package:dio/dio.dart';

import 'session.dart';
import 'token_storage.dart';

/// Holds the current session in memory and in [TokenStorage], and gets new
/// tokens when the access token has expired.
///
/// The important rule: **only one refresh request at a time.** The server
/// rotates refresh tokens, and sending the same refresh token twice is treated
/// as theft (all the user's sessions are revoked). So when several requests
/// fail with 401 at once, they all wait for the same refresh.
class SessionManager {
  SessionManager({required this.storage, required this.dio});

  final TokenStorage storage;

  /// A Dio without the auth interceptor, used only for /auth/refresh.
  final Dio dio;

  Session? _current;
  Future<String?>? _refreshing;

  /// Called when the server refuses to refresh (session revoked or expired),
  /// so the app can return to the login screen.
  void Function()? onSessionEnded;

  Session? get current => _current;

  /// Loads the saved session at app start.
  Future<Session?> restore() async => _current = await storage.read();

  Future<void> start(Session session) async {
    _current = session;
    await storage.save(session);
  }

  /// Keeps the tokens and saves new details of the user (M16: after the
  /// consent is given).
  Future<void> updateUser(AppUser user) async {
    final session = _current;
    if (session == null) return;
    await start(
      Session(
        accessToken: session.accessToken,
        refreshToken: session.refreshToken,
        user: user,
      ),
    );
  }

  Future<void> end() async {
    _current = null;
    await storage.clear();
  }

  /// Returns a new access token, or null if there is none.
  /// Calls made while a refresh is running share that refresh.
  Future<String?> refreshAccessToken() {
    return _refreshing ??= _refresh().whenComplete(() => _refreshing = null);
  }

  Future<String?> _refresh() async {
    final session = _current;
    if (session == null) return null;
    try {
      final response = await dio.post<Map<String, dynamic>>(
        '/auth/refresh',
        data: {'refresh_token': session.refreshToken},
      );
      final renewed = Session.fromJson(response.data!);
      await start(renewed);
      return renewed.accessToken;
    } on DioException catch (e) {
      if (e.response?.statusCode == 401) {
        // The refresh token is expired, revoked, or was already used.
        await end();
        onSessionEnded?.call();
      }
      // On a network error we keep the session: the user can try again.
      return null;
    }
  }
}
