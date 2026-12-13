import 'package:dio/dio.dart' show RequestOptions;
import 'package:eldercare/core/auth/session.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';

Map<String, dynamic> entry(int i, {String specialty = 'orthopedic'}) => {
  'user_id': 'p$i',
  'full_name': 'Physio $i',
  'specialty': specialty,
  'demo_institution': 'Demo Centre $i',
  'is_demo_account': true,
};

/// Answers GET /physiotherapists from [all], honouring q, specialty, limit
/// and offset like the backend.
FakeHandler directoryHandler(List<Map<String, dynamic>> all) {
  return (RequestOptions r) {
    final q = (r.queryParameters['q'] as String?)?.toLowerCase();
    final specialty = r.queryParameters['specialty'] as String?;
    final matches = all
        .where(
          (e) =>
              (q == null ||
                  (e['full_name'] as String).toLowerCase().contains(q)) &&
              (specialty == null || e['specialty'] == specialty),
        )
        .toList();
    final offset = r.queryParameters['offset'] as int;
    final limit = r.queryParameters['limit'] as int;
    return FakeResponse(200, {
      'items': matches.skip(offset).take(limit).toList(),
      'total': matches.length,
    });
  };
}

FakeBackend directoryBackend(List<Map<String, dynamic>> all) {
  final backend = FakeBackend();
  backend.on('GET', '/profiles/me', (_) => FakeResponse.error(404, 'x'));
  backend.on('GET', '/physiotherapists', directoryHandler(all));
  return backend;
}

void main() {
  Future<void> openDirectory(WidgetTester tester, FakeBackend backend) async {
    await pumpApp(
      tester,
      backend: backend,
      storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
    );
    await tester.tap(find.byKey(const Key('open-directory')));
    await tester.pumpAndSettle();
  }

  List<RequestOptions> searches(FakeBackend b) => b.calls('/physiotherapists');

  testWidgets('lists physiotherapists with specialty, institution and demo '
      'badge', (tester) async {
    final backend = directoryBackend([entry(1), entry(2, specialty: 'sports')]);
    await openDirectory(tester, backend);

    expect(find.text('Results: 2'), findsOneWidget);
    expect(find.text('Physio 1'), findsOneWidget);
    expect(find.text('Orthopedic'), findsOneWidget);
    expect(find.text('Demo Centre 2'), findsOneWidget);
    expect(find.text('Sports'), findsOneWidget);
    expect(find.byKey(const Key('demo-badge')), findsNWidgets(2));
    expect(searches(backend).single.queryParameters, {
      'limit': 20,
      'offset': 0,
    });
    await expectAccessibleTapTargets(tester);
  });

  testWidgets('searches by name and filters by specialty', (tester) async {
    final backend = directoryBackend([
      entry(1),
      entry(2, specialty: 'sports'),
      entry(12, specialty: 'sports'),
    ]);
    await openDirectory(tester, backend);

    await tester.enterText(find.byKey(const Key('directory-search')), ' 1 ');
    await tester.tap(find.byKey(const Key('directory-search-button')));
    await tester.pumpAndSettle();
    expect(searches(backend).last.queryParameters['q'], '1');
    expect(find.text('Results: 2'), findsOneWidget);

    await tester.tap(find.byKey(const Key('directory-specialty')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Sports').last);
    await tester.pumpAndSettle();

    expect(searches(backend).last.queryParameters, {
      'q': '1',
      'specialty': 'sports',
      'limit': 20,
      'offset': 0,
    });
    expect(find.text('Physio 12'), findsOneWidget);
    expect(find.text('Physio 1'), findsNothing);
  });

  testWidgets('"Show more" loads the next page', (tester) async {
    final backend = directoryBackend([for (var i = 1; i <= 25; i++) entry(i)]);
    await openDirectory(tester, backend);

    expect(find.text('Results: 25'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.byKey(const Key('directory-more')),
      300,
      scrollable: find.byType(Scrollable).first,
    );
    await tester.tap(find.byKey(const Key('directory-more')));
    await tester.pumpAndSettle();

    expect(searches(backend).last.queryParameters['offset'], 20);
    await tester.scrollUntilVisible(
      find.text('Physio 25'),
      300,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.byKey(const Key('directory-more')), findsNothing);
  });

  testWidgets('no match shows the empty state', (tester) async {
    await openDirectory(tester, directoryBackend([]));

    expect(find.text('No physiotherapists match your search.'), findsOneWidget);
  });

  testWidgets('an error offers retry', (tester) async {
    final backend = directoryBackend([entry(1)]);
    var fail = true;
    final working = directoryHandler([entry(1)]);
    backend.on(
      'GET',
      '/physiotherapists',
      (r) => fail ? FakeResponse.error(500, 'internal_error') : working(r),
    );
    await openDirectory(tester, backend);

    expect(find.text('Something went wrong. Try again.'), findsOneWidget);
    fail = false;
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(find.text('Physio 1'), findsOneWidget);
  });

  testWidgets('Arabic and 1.5x text: no overflow, labels translated', (
    tester,
  ) async {
    await pumpApp(
      tester,
      backend: directoryBackend([entry(1, specialty: 'cardiopulmonary')]),
      storage: MemoryTokenStorage(session('a', 'r', role: UserRole.doctor)),
      textScale: 1.5,
    );
    await setLanguage(tester, 'ar');
    await tester.tap(find.byKey(const Key('open-directory')));
    await tester.pumpAndSettle();

    expect(tester.takeException(), isNull);
    expect(find.text('علاج طبيعي قلبي ورئوي'), findsOneWidget);
    expect(find.text('النتائج: 1'), findsOneWidget);
  });
}
