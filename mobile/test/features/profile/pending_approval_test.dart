// ADR-042: a doctor or physiotherapist who signed up is pending until an
// operator approves the account. The Home shows a calm notice and no actions;
// after approval, "Refresh" opens the normal Home.
import 'package:eldercare/core/api/api_error.dart';
import 'package:eldercare/core/api/error_messages.dart';
import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/features/profile/profile_models.dart';
import 'package:eldercare/l10n/app_localizations_ar.dart';
import 'package:eldercare/l10n/app_localizations_en.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';
import 'profile_screens_test.dart' show providerJson;

Map<String, dynamic> clinician(UserRole role, String status) => {
  ...providerJson(role, completed: true),
  'verification_status': status,
};

FakeBackend backendFor(Map<String, dynamic> profile) {
  final backend = FakeBackend();
  backend.on('GET', '/profiles/me', (_) => FakeResponse(200, profile));
  return backend;
}

void main() {
  test('the profile reads the status; a missing status is not pending', () {
    ProviderProfile parse(Map<String, dynamic> json) =>
        ProviderProfile.fromJson(json);
    expect(
      parse(clinician(UserRole.doctor, 'pending')).pendingApproval,
      isTrue,
    );
    expect(
      parse(clinician(UserRole.doctor, 'approved')).pendingApproval,
      isFalse,
    );
    expect(parse(providerJson(UserRole.doctor)).pendingApproval, isFalse);
  });

  test('the server code has a calm message in both languages', () {
    const error = ApiError('clinician_pending', statusCode: 403);
    expect(
      errorMessage(AppLocalizationsEn(), error),
      'Your account is waiting for approval.',
    );
    expect(
      errorMessage(AppLocalizationsAr(), error),
      'حسابك في انتظار الموافقة.',
    );
  });

  testWidgets('pending doctor: notice, no actions, no dashboard requests; '
      'after approval Refresh opens the Home', (tester) async {
    final profile = clinician(UserRole.doctor, 'pending');
    final backend = backendFor(profile);
    await pumpApp(
      tester,
      backend: backend,
      storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
    );

    expect(find.byKey(const Key('pending-approval')), findsOneWidget);
    expect(find.text('Your account is waiting for approval'), findsOneWidget);
    expect(find.byKey(const Key('demo-badge')), findsOneWidget);
    expect(find.byKey(const Key('open-my-patients')), findsNothing);
    expect(find.byKey(const Key('open-directory')), findsNothing);
    expect(backend.calls('/dashboard/doctor'), isEmpty);
    expect(backend.calls('/dashboard/doctor/follow-up'), isEmpty);

    profile['verification_status'] = 'approved'; // the operator approved it
    await tester.tap(find.byKey(const Key('check-approval')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('pending-approval')), findsNothing);
    expect(find.byKey(const Key('open-my-patients')), findsOneWidget);
    expect(backend.calls('/dashboard/doctor'), isNotEmpty);
  });

  testWidgets('pending physiotherapist: notice and no referral actions', (
    tester,
  ) async {
    final backend = backendFor(clinician(UserRole.physiotherapist, 'pending'));
    await pumpApp(
      tester,
      backend: backend,
      storage: MemoryTokenStorage(
        session('a', 'r', role: UserRole.physiotherapist),
      ),
    );

    expect(find.byKey(const Key('pending-approval')), findsOneWidget);
    expect(find.byKey(const Key('open-referrals')), findsNothing);
    expect(backend.calls('/dashboard/physiotherapist'), isEmpty);
  });

  testWidgets('approved doctor: no notice, the usual Home', (tester) async {
    await pumpApp(
      tester,
      backend: backendFor(clinician(UserRole.doctor, 'approved')),
      storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
    );

    expect(find.byKey(const Key('pending-approval')), findsNothing);
    expect(find.byKey(const Key('open-my-patients')), findsOneWidget);
  });

  testWidgets('Arabic: the notice reads calmly at 2x text', (tester) async {
    await pumpApp(
      tester,
      backend: backendFor(clinician(UserRole.doctor, 'pending')),
      storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
      languageStore: MemoryLanguageStore('ar'),
      textScale: 2.0,
    );

    expect(find.text('حسابك في انتظار الموافقة'), findsOneWidget);
    expect(find.text('تحديث'), findsOneWidget);
    expect(tester.takeException(), isNull); // no overflow
  });
}
