import 'package:dio/dio.dart';
import 'package:eldercare/app.dart';
import 'package:eldercare/core/auth/token_storage.dart';
import 'package:eldercare/features/health/health_repository.dart';
import 'package:eldercare/features/medications/local_reminders.dart';
import 'package:eldercare/features/medications/reminder_setup.dart';
import 'package:eldercare/features/records/document_files.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/fake_backend.dart';

class FakeHealthRepository extends HealthRepository {
  FakeHealthRepository(this.result) : super(Dio());
  HealthStatus result;
  int calls = 0;

  @override
  Future<HealthStatus> check() async {
    calls++;
    return result;
  }
}

/// Opens the status screen from the first screen (signed out, the role
/// choice since M16), with a long press on the app name.
Future<FakeHealthRepository> pumpApp(
  WidgetTester tester,
  HealthStatus result,
) async {
  final fake = FakeHealthRepository(result);
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        healthRepositoryProvider.overrideWithValue(fake),
        tokenStorageProvider.overrideWithValue(MemoryTokenStorage()),
        documentFilesProvider.overrideWithValue(FakeDocumentFiles()),
        localRemindersProvider.overrideWithValue(FakeLocalReminders()),
        deviceTimezoneProvider.overrideWith((_) async => 'Africa/Cairo'),
      ],
      child: const ElderCareApp(),
    ),
  );
  await tester.pumpAndSettle();
  // Developer tool: a long press on the app name on the role choice.
  await tester.longPress(find.byKey(const Key('app-title')));
  await tester.pumpAndSettle();
  return fake;
}

void main() {
  testWidgets('the first screen has no server status link', (tester) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          healthRepositoryProvider.overrideWithValue(
            FakeHealthRepository(const HealthOk('0.1.0')),
          ),
          tokenStorageProvider.overrideWithValue(MemoryTokenStorage()),
          documentFilesProvider.overrideWithValue(FakeDocumentFiles()),
          localRemindersProvider.overrideWithValue(FakeLocalReminders()),
          deviceTimezoneProvider.overrideWith((_) async => 'Africa/Cairo'),
        ],
        child: const ElderCareApp(),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('role-continue')), findsOneWidget);
    expect(find.byKey(const Key('server-status-link')), findsNothing);
    expect(find.text('Server status'), findsNothing);
    // A plain tap on the app name does nothing.
    await tester.tap(find.byKey(const Key('app-title')));
    await tester.pumpAndSettle();
    expect(find.text('System status'), findsNothing);
  });

  testWidgets('shows OK status with backend version (English, LTR)', (
    tester,
  ) async {
    await pumpApp(tester, const HealthOk('0.1.0'));

    expect(find.text('System status'), findsOneWidget);
    expect(find.text('Server and database are working'), findsOneWidget);
    expect(find.text('Backend version 0.1.0'), findsOneWidget);
    expect(find.byIcon(Icons.check_circle), findsOneWidget);
    final direction = Directionality.of(
      tester.element(find.text('System status')),
    );
    expect(direction, TextDirection.ltr);
  });

  testWidgets('language switch changes text to Arabic and layout to RTL', (
    tester,
  ) async {
    await pumpApp(tester, const HealthOk('0.1.0'));

    await tester.tap(find.byKey(const Key('language-switch')).last);
    await tester.pumpAndSettle();

    expect(find.text('حالة النظام'), findsOneWidget);
    expect(find.text('السيرفر وقاعدة البيانات شغالين'), findsOneWidget);
    final direction = Directionality.of(
      tester.element(find.text('حالة النظام')),
    );
    expect(direction, TextDirection.rtl);

    // And back to English.
    await tester.tap(find.byKey(const Key('language-switch')).last);
    await tester.pumpAndSettle();
    expect(find.text('System status'), findsOneWidget);
  });

  testWidgets('shows database-down state with warning icon', (tester) async {
    await pumpApp(tester, const HealthDatabaseDown());

    expect(
      find.text('The server is running, but the database is not reachable'),
      findsOneWidget,
    );
    expect(find.byIcon(Icons.warning_amber_rounded), findsOneWidget);
  });

  testWidgets('shows unreachable state and retry calls the backend again', (
    tester,
  ) async {
    final fake = await pumpApp(tester, const HealthUnreachable());

    expect(find.text('Cannot reach the server'), findsOneWidget);
    expect(find.byIcon(Icons.cloud_off), findsOneWidget);
    expect(fake.calls, 1);

    fake.result = const HealthOk('0.1.0');
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();

    expect(fake.calls, 2);
    expect(find.text('Server and database are working'), findsOneWidget);
  });
}
