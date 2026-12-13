import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/core/routing/app_router.dart';
import 'package:eldercare/features/auth/auth_controller.dart';
import 'package:flutter_test/flutter_test.dart';

SignedIn signedIn(UserRole role) =>
    SignedIn(AppUser(id: 'u1', email: 'x@example.test', role: role));

void main() {
  test('while the saved session loads, only the splash screen is shown', () {
    expect(redirectFor(const AuthRestoring(), '/login'), '/splash');
    expect(redirectFor(const AuthRestoring(), '/splash'), isNull);
  });

  test('signed out: login, register and status only', () {
    const out = SignedOut();
    expect(redirectFor(out, '/login'), isNull);
    expect(redirectFor(out, '/register'), isNull);
    expect(redirectFor(out, '/status'), isNull);
    expect(redirectFor(out, '/patient'), '/login');
    expect(redirectFor(out, '/profile'), '/login');
    expect(redirectFor(out, '/splash'), '/login');
  });

  test('signed in: login and register lead to the role home', () {
    expect(redirectFor(signedIn(UserRole.patient), '/login'), '/patient');
    expect(redirectFor(signedIn(UserRole.doctor), '/splash'), '/doctor');
    expect(
      redirectFor(signedIn(UserRole.physiotherapist), '/register'),
      '/physiotherapist',
    );
  });

  test("a role cannot open another role's screens", () {
    expect(redirectFor(signedIn(UserRole.patient), '/doctor'), '/patient');
    expect(
      redirectFor(signedIn(UserRole.patient), '/doctor/physiotherapists'),
      '/patient',
    );
    expect(
      redirectFor(
        signedIn(UserRole.physiotherapist),
        '/doctor/physiotherapists',
      ),
      '/physiotherapist',
    );
    expect(redirectFor(signedIn(UserRole.doctor), '/patient'), '/doctor');
  });

  test('shared screens stay open for every role', () {
    for (final role in UserRole.values) {
      expect(redirectFor(signedIn(role), '/profile'), isNull);
      expect(redirectFor(signedIn(role), '/status'), isNull);
      expect(redirectFor(signedIn(role), homePath(role)), isNull);
    }
    expect(
      redirectFor(signedIn(UserRole.doctor), '/doctor/physiotherapists'),
      isNull,
    );
  });
}
