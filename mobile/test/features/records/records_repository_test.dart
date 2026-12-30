import 'dart:io';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:eldercare/core/api/api_error.dart';
import 'package:eldercare/core/api/error_messages.dart';
import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/features/records/records_models.dart';
import 'package:eldercare/features/records/records_repository.dart';
import 'package:eldercare/l10n/app_localizations_ar.dart';
import 'package:eldercare/l10n/app_localizations_en.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/fake_backend.dart';
import '../../support/records_fixtures.dart';

void main() {
  late FakeBackend backend;
  late RecordsRepository repository;

  setUp(() {
    backend = FakeBackend();
    final dio = Dio(BaseOptions(baseUrl: 'http://test'))
      ..httpClientAdapter = backend;
    repository = RecordsRepository(dio);
  });

  test('history: parses entries and who recorded them', () async {
    backend.on(
      'GET',
      '/patients/p1/history',
      (_) => FakeResponse(200, items([historyJson()])),
    );

    final entry = (await repository.history('p1')).single;

    expect(entry.category, HistoryCategory.chronicCondition);
    expect(entry.description, 'Type 2 diabetes');
    expect(entry.onsetDate, DateTime(2015, 3, 1));
    expect(entry.recorder.role, UserRole.patient);
    expect(entry.recordedBy('u1'), isTrue);
    expect(entry.recordedBy('doc1'), isFalse);
  });

  test('add sends POST; edit sends PATCH to the entry', () async {
    backend.on(
      'POST',
      '/patients/p1/diagnoses',
      (_) => FakeResponse(201, diagnosisJson()),
    );
    backend.on(
      'PATCH',
      '/patients/p1/diagnoses/d1',
      (_) => FakeResponse(200, diagnosisJson(notes: null)),
    );

    await repository.saveDiagnosis('p1', {
      'title': 'Hypertension',
      'diagnosed_on': '2026-11-20',
    });
    final edited = await repository.saveDiagnosis('p1', {
      'notes': null,
    }, entryId: 'd1');

    expect(backend.calls('/patients/p1/diagnoses').single.data, {
      'title': 'Hypertension',
      'diagnosed_on': '2026-11-20',
    });
    expect(backend.calls('/patients/p1/diagnoses/d1').single.data, {
      'notes': null,
    });
    expect(edited.notes, isNull);
    expect(edited.recorder.role, UserRole.doctor);
  });

  test('allergies parse the severity', () async {
    backend.on(
      'GET',
      '/patients/p1/allergies',
      (_) => FakeResponse(200, items([allergyJson(severity: 'severe')])),
    );

    expect(
      (await repository.allergies('p1')).single.severity,
      AllergySeverity.severe,
    );
  });

  test('vitals: sends type and days; parses values and local time', () async {
    backend.on(
      'GET',
      '/patients/p1/vitals',
      (_) => FakeResponse(200, {
        'items': [
          vitalJson(),
          vitalJson(id: 'v2', type: 'temperature', value: {'value': 37.2}),
        ],
        'total': 2,
      }),
    );

    final page = await repository.vitals(
      'p1',
      type: VitalType.bloodPressure,
      days: 30,
    );

    expect(backend.calls('/patients/p1/vitals').single.queryParameters, {
      'vital_type': 'blood_pressure',
      'days': 30,
      'limit': 500,
      'offset': 0,
    });
    expect(page.total, 2);
    expect(page.items.first.systolic, 130);
    expect(page.items.first.diastolic, 85);
    expect(page.items.first.measuredAt.isUtc, isFalse);
    expect(
      page.items.first.measuredAt,
      DateTime.utc(2026, 12, 10, 7, 30).toLocal(),
    );
    expect(page.items.last.single, 37.2);
  });

  test('a new vital sends its type and UTC time; an edit never sends the '
      'type', () async {
    backend.on(
      'POST',
      '/patients/p1/vitals',
      (_) => FakeResponse(201, vitalJson()),
    );
    backend.on(
      'PATCH',
      '/patients/p1/vitals/v1',
      (_) => FakeResponse(200, vitalJson()),
    );
    final at = DateTime.utc(2026, 12, 10, 7, 30);

    await repository.saveVital(
      'p1',
      type: VitalType.heartRate,
      value: {'value': 72},
      measuredAt: at.toLocal(),
    );
    await repository.saveVital(
      'p1',
      value: {'value': 75},
      measuredAt: at.toLocal(),
      entryId: 'v1',
    );

    expect(backend.calls('/patients/p1/vitals').single.data, {
      'vital_type': 'heart_rate',
      'value': {'value': 72},
      'measured_at': '2026-12-10T07:30:00.000Z',
    });
    expect(backend.calls('/patients/p1/vitals/v1').single.data, {
      'value': {'value': 75},
      'measured_at': '2026-12-10T07:30:00.000Z',
    });
  });

  test('upload sends the title and file as multipart and reports '
      'progress', () async {
    final dir = Directory.systemTemp.createTempSync('upload');
    addTearDown(() => dir.deleteSync(recursive: true));
    final file = File('${dir.path}/scan.pdf')..writeAsBytesSync([37, 80, 68]);
    backend.on(
      'POST',
      '/patients/p1/documents',
      (_) => FakeResponse(201, documentJson()),
    );
    final progress = <double>[];

    final document = await repository.uploadDocument(
      'p1',
      title: 'Blood test',
      file: await MultipartFile.fromFile(file.path, filename: 'scan.pdf'),
      onProgress: progress.add,
    );

    final form =
        backend.calls('/patients/p1/documents').single.data as FormData;
    expect(form.fields.single.key, 'title');
    expect(form.fields.single.value, 'Blood test');
    expect(form.files.single.key, 'file');
    expect(form.files.single.value.filename, 'scan.pdf');
    expect(progress, isNotEmpty);
    expect(progress.last, 1.0);
    expect(document.title, 'Blood test');
    expect(document.extension, 'pdf');
    expect(document.isImage, isFalse);
  });

  test('download returns the file bytes', () async {
    backend.on(
      'GET',
      '/documents/doc-1/download',
      (_) => FakeResponse(200, Uint8List.fromList([37, 80, 68, 70])),
    );

    expect(await repository.downloadDocument('doc-1'), [37, 80, 68, 70]);
  });

  test('a refused download still gives the error code (the body arrives as '
      'bytes)', () async {
    backend.on(
      'GET',
      '/documents/doc-1/download',
      (_) => FakeResponse.error(500, 'file_unavailable'),
    );

    await expectLater(
      repository.downloadDocument('doc-1'),
      throwsA(
        isA<ApiError>()
            .having((e) => e.code, 'code', 'file_unavailable')
            .having((e) => e.statusCode, 'status', 500),
      ),
    );
  });

  test('server errors become ApiErrors with translated messages', () async {
    backend.on(
      'POST',
      '/patients/p1/vitals',
      (_) => FakeResponse.error(422, 'vital_out_of_range', {
        'field': 'value',
        'min': 20,
        'max': 250,
      }),
    );

    final error = await repository
        .saveVital(
          'p1',
          type: VitalType.heartRate,
          value: {'value': 300},
          measuredAt: DateTime.now(),
        )
        .then<ApiError?>((_) => null, onError: (Object e) => e as ApiError);

    expect(error?.code, 'vital_out_of_range');
    expect(
      errorMessage(AppLocalizationsEn(), error!),
      'Enter a value between 20 and 250.',
    );
    expect(
      errorMessage(AppLocalizationsAr(), error),
      'الرقم لازم يكون بين 20 و250.',
    );
    expect(
      errorMessage(AppLocalizationsEn(), const ApiError('file_too_large')),
      'The file is larger than 10 MB. Choose a smaller file.',
    );
  });
}
