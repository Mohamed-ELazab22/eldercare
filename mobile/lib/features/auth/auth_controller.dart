import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_client.dart';
import '../../core/auth/session.dart';
import '../../core/auth/session_manager.dart';
import 'auth_repository.dart';

/// Where the user is: still loading the saved session, signed out, or signed in.
/// The router uses this to choose the screen (login, or the role's home).
sealed class AuthState {
  const AuthState();
}

class AuthRestoring extends AuthState {
  const AuthRestoring();
}

class SignedOut extends AuthState {
  const SignedOut();
}

class SignedIn extends AuthState {
  const SignedIn(this.user);
  final AppUser user;
}

class AuthController extends Notifier<AuthState> {
  SessionManager get _session => ref.read(sessionManagerProvider);
  AuthRepository get _repository => ref.read(authRepositoryProvider);

  @override
  AuthState build() {
    // If the server refuses to refresh (expired, revoked, deactivated), go to login.
    _session.onSessionEnded = () => state = const SignedOut();
    unawaited(_restore());
    return const AuthRestoring();
  }

  Future<void> _restore() async {
    final saved = await _session.restore();
    state = saved == null ? const SignedOut() : SignedIn(saved.user);
  }

  /// Throws an ApiError (for example `invalid_credentials`) on failure.
  Future<void> login(String email, String password) async {
    final session = await _repository.login(email: email, password: password);
    await _start(session);
  }

  Future<void> register({
    required String email,
    required String password,
    required String fullName,
    required UserRole role,
  }) async {
    final session = await _repository.register(
      email: email,
      password: password,
      fullName: fullName,
      role: role,
    );
    await _start(session);
  }

  /// Forgets the tokens at once, then tells the server (without waiting).
  Future<void> logout() async {
    final refreshToken = _session.current?.refreshToken;
    await _session.end();
    state = const SignedOut();
    if (refreshToken != null) unawaited(_repository.logout(refreshToken));
  }

  /// Other sessions are signed out by the server; this one gets new tokens.
  Future<void> changePassword(String current, String newPassword) async {
    final session = await _repository.changePassword(
      currentPassword: current,
      newPassword: newPassword,
    );
    await _session.start(session);
  }

  /// FR-009: the account is closed and the user returns to the login screen.
  Future<void> deactivate(String password) async {
    await _repository.deactivate(password: password);
    await _session.end();
    state = const SignedOut();
  }

  Future<void> _start(Session session) async {
    await _session.start(session);
    state = SignedIn(session.user);
  }
}

final authControllerProvider = NotifierProvider<AuthController, AuthState>(
  AuthController.new,
);
