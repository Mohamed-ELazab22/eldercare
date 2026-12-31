import 'dart:async';

import 'package:dio/dio.dart' show RequestOptions;
import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/core/text/bidi.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/care_fixtures.dart';
import '../../support/fake_backend.dart';

/// A backend holding a list of relationships; PUT and terminate change it.
class CareBackend {
  CareBackend(this.items) {
    backend.on('GET', '/profiles/me', (_) => FakeResponse.error(404, 'x'));
    backend.on(
      'GET',
      '/invitations',
      (_) => const FakeResponse(200, {'items': []}),
    );
    backend.on(
      'GET',
      '/relationships',
      (_) => FakeResponse(200, {'items': items}),
    );
    for (final item in items) {
      final id = item['id'] as String;
      backend.on('PUT', '/relationships/$id/consents', (
        RequestOptions r,
      ) async {
        await putGate?.future;
        item['scopes'] = (r.data as Map)['scopes'];
        return FakeResponse(200, item);
      });
      backend.on('POST', '/relationships/$id/terminate', (_) {
        items.remove(item);
        return FakeResponse(200, {...item, 'status': 'terminated'});
      });
    }
  }

  final backend = FakeBackend();
  final List<Map<String, dynamic>> items;

  /// When set, PUT answers only after it completes (to see the waiting state).
  Completer<void>? putGate;
}

Future<void> openList(
  WidgetTester tester,
  CareBackend care,
  UserRole role, {
  double textScale = 1.0,
}) async {
  await pumpApp(
    tester,
    backend: care.backend,
    storage: MemoryTokenStorage(session('a', 'r', role: role)),
    textScale: textScale,
  );
  final button = role == UserRole.patient
      ? 'open-care-team'
      : 'open-my-patients';
  await scrollTo(tester, find.byKey(Key(button)));
  await tester.tap(find.byKey(Key(button)));
  await tester.pumpAndSettle();
}

SwitchListTile switchFor(
  WidgetTester tester,
  String relationshipId,
  String scope,
) => tester.widget<SwitchListTile>(
  find.byKey(Key('scope-$relationshipId-$scope')),
);

void main() {
  group('patient care team', () {
    testWidgets('shows each doctor with the four scope switches', (
      tester,
    ) async {
      final care = CareBackend([relationshipJson()]);
      await openList(tester, care, UserRole.patient);

      expect(find.text('My care team'), findsOneWidget);
      expect(find.text(isolatedPart('Dr. Mona Adel')), findsOneWidget);
      expect(find.text('Geriatrics'), findsOneWidget);
      expect(find.byKey(const Key('demo-badge')), findsOneWidget);
      expect(switchFor(tester, 'r1', 'medical_records').value, isTrue);
      expect(switchFor(tester, 'r1', 'medications').value, isFalse);
      expect(switchFor(tester, 'r1', 'documents').value, isFalse);
      expect(switchFor(tester, 'r1', 'rehabilitation').value, isFalse);
    });

    testWidgets('a switch moves only after the server confirms', (
      tester,
    ) async {
      final care = CareBackend([relationshipJson()])..putGate = Completer();
      await openList(tester, care, UserRole.patient);

      await scrollTo(tester, find.byKey(const Key('scope-r1-documents')));
      await tester.tap(find.byKey(const Key('scope-r1-documents')));
      // Let the request reach the fake server (it then waits on putGate).
      for (
        var i = 0;
        i < 10 && care.backend.calls('/relationships/r1/consents').isEmpty;
        i++
      ) {
        await tester.pump(const Duration(milliseconds: 10));
      }

      // Waiting for the server: unchanged and disabled.
      expect(switchFor(tester, 'r1', 'documents').value, isFalse);
      expect(switchFor(tester, 'r1', 'documents').onChanged, isNull);
      expect(care.backend.calls('/relationships/r1/consents').single.data, {
        'scopes': ['medical_records', 'documents'],
      });

      care.putGate!.complete();
      await tester.pumpAndSettle();

      expect(switchFor(tester, 'r1', 'documents').value, isTrue);
      expect(switchFor(tester, 'r1', 'documents').onChanged, isNotNull);
      expect(find.text('Sharing updated'), findsOneWidget);
    });

    testWidgets('a refused change keeps the switch and reloads the list', (
      tester,
    ) async {
      final care = CareBackend([relationshipJson()]);
      care.backend.on(
        'PUT',
        '/relationships/r1/consents',
        (_) => FakeResponse.error(409, 'relationship_ended'),
      );
      await openList(tester, care, UserRole.patient);
      final loadsBefore = care.backend.calls('/relationships').length;

      await tester.tap(find.byKey(const Key('scope-r1-medical_records')));
      await tester.pumpAndSettle();

      expect(find.text('This care relationship has ended.'), findsOneWidget);
      expect(switchFor(tester, 'r1', 'medical_records').value, isTrue);
      expect(care.backend.calls('/relationships').length, loadsBefore + 1);
    });

    testWidgets('ending a relationship asks first and removes the doctor', (
      tester,
    ) async {
      final care = CareBackend([relationshipJson()]);
      await openList(tester, care, UserRole.patient);

      await scrollTo(tester, find.byKey(const Key('end-relationship-r1')));
      await tester.tap(find.byKey(const Key('end-relationship-r1')));
      await tester.pumpAndSettle();
      expect(
        find.text(
          'End your connection with ${isolatedPart('Dr. Mona Adel')}? The doctor will '
          'immediately lose access to all your information.',
        ),
        findsOneWidget,
      );
      await tester.tap(find.byKey(const Key('confirm-end-relationship')));
      await tester.pumpAndSettle();

      expect(care.backend.calls('/relationships/r1/terminate'), hasLength(1));
      expect(find.text('Relationship ended'), findsOneWidget);
      expect(find.byKey(const Key('relationship-r1')), findsNothing);
      expect(
        find.text(
          'No doctor is connected yet. Invite a doctor or enter a '
          "doctor's code.",
        ),
        findsOneWidget,
      );
    });

    testWidgets('invite and enter-code open from the care team', (
      tester,
    ) async {
      final care = CareBackend([]);
      await openList(tester, care, UserRole.patient);

      await tester.tap(find.byKey(const Key('open-invite')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('scope-medical_records')), findsOneWidget);

      await tester.pageBack();
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('open-enter-code')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('code-field')), findsOneWidget);
    });
  });

  group('doctor patient list', () {
    testWidgets('shows name, age, gender and what the patient shares', (
      tester,
    ) async {
      final care = CareBackend([
        relationshipJson(
          scopes: ['medications', 'documents'],
          counterpart: patientCounterpartJson(),
        ),
        relationshipJson(
          id: 'r2',
          scopes: [],
          counterpart: patientCounterpartJson(id: 'p2', name: 'Omar Hassan'),
        ),
      ]);
      await openList(tester, care, UserRole.doctor);

      expect(find.text('My patients'), findsOneWidget);
      expect(find.text('Sara Ali'), findsOneWidget);
      expect(find.text('76 years · Female'), findsWidgets);
      expect(find.text('Medications'), findsOneWidget);
      expect(find.text('Documents'), findsOneWidget);
      // A doctor cannot change scopes: no switches at all.
      expect(find.byType(SwitchListTile), findsNothing);

      await scrollTo(tester, find.byKey(const Key('relationship-r2')));
      expect(find.text('Nothing shared'), findsOneWidget);
    });

    testWidgets('a doctor can end a relationship after confirming', (
      tester,
    ) async {
      final care = CareBackend([
        relationshipJson(counterpart: patientCounterpartJson()),
      ]);
      await openList(tester, care, UserRole.doctor);

      await scrollTo(tester, find.byKey(const Key('end-relationship-r1')));
      await tester.tap(find.byKey(const Key('end-relationship-r1')));
      await tester.pumpAndSettle();
      expect(
        find.text(
          'End your connection with ${isolatedPart('Sara Ali')}? You will immediately lose '
          "access to this patient's information.",
        ),
        findsOneWidget,
      );
      await tester.tap(find.byKey(const Key('confirm-end-relationship')));
      await tester.pumpAndSettle();

      expect(care.backend.calls('/relationships/r1/terminate'), hasLength(1));
      expect(find.byKey(const Key('relationship-r1')), findsNothing);
    });

    testWidgets('empty list explains how to connect', (tester) async {
      await openList(tester, CareBackend([]), UserRole.doctor);
      expect(
        find.text(
          'No patient is connected yet. Invite a patient or enter a '
          "patient's code.",
        ),
        findsOneWidget,
      );
    });
  });

  testWidgets('a physiotherapist home has no care relationship entries', (
    tester,
  ) async {
    await pumpApp(
      tester,
      backend: CareBackend([]).backend,
      storage: MemoryTokenStorage(
        session('a', 'r', role: UserRole.physiotherapist),
      ),
    );

    expect(find.byKey(const Key('open-care-team')), findsNothing);
    expect(find.byKey(const Key('open-my-patients')), findsNothing);
  });

  group('layout', () {
    for (final language in ['en', 'ar']) {
      for (final role in [UserRole.patient, UserRole.doctor]) {
        testWidgets('${role.apiName} list: large text, $language', (
          tester,
        ) async {
          final care = CareBackend([
            relationshipJson(
              scopes: ['medical_records', 'rehabilitation'],
              counterpart: role == UserRole.patient
                  ? doctorCounterpartJson()
                  : patientCounterpartJson(),
            ),
          ]);
          await openList(tester, care, role, textScale: 1.5);
          await setLanguage(tester, language);

          expect(tester.takeException(), isNull);
          expect(
            directionOf(tester, find.byKey(const Key('relationship-r1'))),
            language == 'ar' ? TextDirection.rtl : TextDirection.ltr,
          );
          await expectAccessibleTapTargets(tester);
          await scrollTo(tester, find.byKey(const Key('end-relationship-r1')));
          expect(tester.takeException(), isNull);
          await expectAccessibleTapTargets(tester);
        });
      }
    }
  });
}
