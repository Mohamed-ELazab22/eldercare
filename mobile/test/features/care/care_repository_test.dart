import 'package:dio/dio.dart';
import 'package:eldercare/core/api/api_error.dart';
import 'package:eldercare/core/api/error_messages.dart';
import 'package:eldercare/features/care/care_models.dart';
import 'package:eldercare/features/care/care_repository.dart';
import 'package:eldercare/l10n/app_localizations_en.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/care_fixtures.dart';
import '../../support/fake_backend.dart';

void main() {
  late FakeBackend backend;
  late CareRepository repository;

  setUp(() {
    backend = FakeBackend();
    final dio = Dio(BaseOptions(baseUrl: 'http://test'))
      ..httpClientAdapter = backend;
    repository = CareRepository(dio);
  });

  test('a patient invitation sends the scopes in fixed order', () async {
    backend.on(
      'POST',
      '/invitations',
      (_) => FakeResponse(201, invitationJson()),
    );

    final invitation = await repository.createInvitation(
      scopes: [Scope.medications, Scope.medicalRecords],
    );

    expect(backend.calls('/invitations').single.data, {
      'proposed_scopes': ['medical_records', 'medications'],
    });
    expect(invitation.code, 'ABCD-EFGH');
    expect(invitation.isOpen, isTrue);
    expect(invitation.proposedScopes, [
      Scope.medicalRecords,
      Scope.medications,
    ]);
  });

  test('a doctor invitation sends no scopes', () async {
    backend.on(
      'POST',
      '/invitations',
      (_) => FakeResponse(201, invitationJson(scopes: null)),
    );

    final invitation = await repository.createInvitation();

    expect(backend.calls('/invitations').single.data, <String, dynamic>{});
    expect(invitation.proposedScopes, isEmpty);
  });

  test('preview, accept and reject send the code in the body', () async {
    backend.on(
      'POST',
      '/invitations/preview',
      (_) => FakeResponse(200, previewJson()),
    );
    backend.on(
      'POST',
      '/invitations/accept',
      (_) => FakeResponse(201, relationshipJson()),
    );
    backend.on('POST', '/invitations/reject', (_) => const FakeResponse(204));

    final preview = await repository.preview('ABCD-EFGH');
    await repository.accept('ABCD-EFGH', scopes: [Scope.documents]);
    await repository.accept('ABCD-EFGH');
    await repository.reject('ABCD-EFGH');

    expect(preview.fromDoctor, isTrue);
    expect(preview.isDemoAccount, isTrue);
    final accepts = backend.calls('/invitations/accept');
    expect(accepts[0].data, {
      'code': 'ABCD-EFGH',
      'scopes': ['documents'],
    });
    // A doctor accepting sends no scopes at all.
    expect(accepts[1].data, {'code': 'ABCD-EFGH'});
    expect(backend.calls('/invitations/reject').single.data, {
      'code': 'ABCD-EFGH',
    });
    for (final r in backend.requests) {
      expect(r.path, isNot(contains('ABCD')));
    }
  });

  test('relationships are parsed with scopes and counterpart', () async {
    backend.on(
      'GET',
      '/relationships',
      (_) => FakeResponse(200, {
        'items': [
          relationshipJson(scopes: ['documents', 'medical_records']),
          relationshipJson(id: 'r2', counterpart: patientCounterpartJson()),
        ],
      }),
    );

    final items = await repository.relationships();

    expect(items[0].scopes, [Scope.medicalRecords, Scope.documents]);
    expect(items[0].counterpart.isDemoAccount, isTrue);
    expect(items[1].counterpart.age, 76);
    expect(items[1].counterpart.gender, 'female');
  });

  test(
    'changing scopes sends the full set; ending uses its own path',
    () async {
      backend.on(
        'PUT',
        '/relationships/r1/consents',
        (_) => FakeResponse(200, relationshipJson(scopes: [])),
      );
      backend.on(
        'POST',
        '/relationships/r1/terminate',
        (_) => FakeResponse(200, relationshipJson()),
      );

      final updated = await repository.setScopes('r1', []);
      await repository.terminate('r1');

      expect(backend.calls('/relationships/r1/consents').single.data, {
        'scopes': <String>[],
      });
      expect(updated.scopes, isEmpty);
      expect(backend.calls('/relationships/r1/terminate'), hasLength(1));
    },
  );

  test('server error codes become translated messages', () async {
    backend.on(
      'POST',
      '/invitations/accept',
      (_) => FakeResponse.error(410, 'invitation_expired'),
    );

    final error = await repository
        .accept('ABCD-EFGH')
        .then<Object?>((_) => null, onError: (Object e) => e);

    expect(error, isA<ApiError>());
    expect((error as ApiError).statusCode, 410);
    expect(
      errorMessage(AppLocalizationsEn(), error),
      'This code has expired. Ask for a new one.',
    );
  });
}
