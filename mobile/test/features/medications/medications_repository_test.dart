import 'package:dio/dio.dart';
import 'package:eldercare/core/api/api_error.dart';
import 'package:eldercare/core/api/error_messages.dart';
import 'package:eldercare/features/medications/medications_models.dart';
import 'package:eldercare/features/medications/medications_repository.dart';
import 'package:eldercare/l10n/app_localizations_ar.dart';
import 'package:eldercare/l10n/app_localizations_en.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/fake_backend.dart';
import '../../support/medications_fixtures.dart';

Map<String, dynamic> items(List<Map<String, dynamic>> list) => {'items': list};

void main() {
  late FakeBackend backend;
  late MedicationsRepository repository;
  final dose = DateTime.utc(2026, 12, 18, 6); // 08:00 in Cairo

  setUp(() {
    backend = FakeBackend();
    final dio = Dio(BaseOptions(baseUrl: 'http://test'))
      ..httpClientAdapter = backend;
    repository = MedicationsRepository(dio);
  });

  test('medications: parses prescriber, schedule and state', () async {
    backend.on(
      'GET',
      '/patients/p1/medications',
      (_) => FakeResponse(
        200,
        items([
          medicationJson(),
          medicationJson(
            id: 'm2',
            state: 'stopped',
            stoppedAt: '2026-12-10T10:00:00Z',
            stoppedReason: 'Side effects',
          ),
        ]),
      ),
    );

    final [active, stopped] = await repository.medications('p1');

    expect(active.enteredName, 'Amlodipine 5 mg');
    expect(active.prescriber.fullName, 'Dr. Omar Hassan');
    expect(active.schedule.kind, ScheduleKind.fixedTimes);
    expect(active.schedule.times, ['08:00', '20:00']);
    expect(active.schedule.everyDay, isTrue);
    expect(active.schedule.startDate, DateTime(2026, 12, 1));
    expect(active.schedule.endDate, isNull);
    expect(active.canChange('doc1'), isTrue);
    expect(active.canChange('doc2'), isFalse);
    expect(stopped.isStopped, isTrue);
    expect(stopped.canChange('doc1'), isFalse);
    expect(stopped.stoppedAt, DateTime.utc(2026, 12, 10, 10));
    expect(stopped.stoppedReason, 'Side effects');
  });

  test('schedule toJson sorts times and days and formats dates', () {
    final schedule = Schedule(
      kind: ScheduleKind.fixedTimes,
      times: const ['20:00', '08:00'],
      daysOfWeek: const [5, 1],
      startDate: DateTime(2027, 1, 3),
      endDate: DateTime(2027, 2, 1),
    );

    expect(schedule.toJson(), {
      'kind': 'fixed_times',
      'times': ['08:00', '20:00'],
      'days_of_week': [1, 5],
      'start_date': '2027-01-03',
      'end_date': '2027-02-01',
    });
  });

  test('an as-needed schedule sends no times', () {
    final schedule = Schedule(
      kind: ScheduleKind.asNeeded,
      times: const ['08:00'],
      startDate: DateTime(2027, 1, 3),
    );

    expect(schedule.toJson()['times'], isEmpty);
    expect(schedule.toJson()['end_date'], isNull);
  });

  test('add, edit and stop a medication use the right requests', () async {
    backend.on(
      'POST',
      '/patients/p1/medications',
      (_) => FakeResponse(201, medicationJson()),
    );
    backend.on(
      'PATCH',
      '/patients/p1/medications/m1',
      (_) => FakeResponse(200, medicationJson(dosage: '2 tablets')),
    );
    backend.on(
      'POST',
      '/patients/p1/medications/m1/stop',
      (_) => FakeResponse(200, medicationJson(state: 'stopped')),
    );

    await repository.addMedication('p1', {'entered_name': 'Amlodipine 5 mg'});
    final edited = await repository.editMedication('p1', 'm1', {
      'dosage': '2 tablets',
    });
    final stopped = await repository.stopMedication('p1', 'm1', reason: 'Done');

    expect(backend.calls('/patients/p1/medications').single.data, {
      'entered_name': 'Amlodipine 5 mg',
    });
    expect(edited.dosage, '2 tablets');
    expect(backend.calls('/patients/p1/medications/m1/stop').single.data, {
      'reason': 'Done',
    });
    expect(stopped.isStopped, isTrue);
  });

  test('personal reminders: list, add, edit, delete', () async {
    backend.on(
      'GET',
      '/personal-reminders',
      (_) => FakeResponse(200, items([reminderJson(shared: true)])),
    );
    backend.on(
      'POST',
      '/personal-reminders',
      (_) => FakeResponse(201, reminderJson()),
    );
    backend.on(
      'PATCH',
      '/personal-reminders/r1',
      (_) => FakeResponse(200, reminderJson(shared: true)),
    );
    backend.on(
      'DELETE',
      '/personal-reminders/r1',
      (_) => const FakeResponse(204),
    );

    final reminder = (await repository.myReminders()).single;
    await repository.addReminder({'medication_name': 'Vitamin D'});
    final edited = await repository.editReminder('r1', {
      'shared_with_doctors': true,
    });
    await repository.deleteReminder('r1');

    expect(reminder.medicationName, 'Vitamin D');
    expect(reminder.dosageNote, '1 capsule');
    expect(reminder.sharedWithDoctors, isTrue);
    expect(reminder.schedule.times, ['14:00']);
    expect(edited.sharedWithDoctors, isTrue);
    expect(
      backend.calls('/personal-reminders/r1').map((r) => r.method).toList(),
      ['PATCH', 'DELETE'],
    );
  });

  test('a doctor reads the shared reminders of one patient', () async {
    backend.on(
      'GET',
      '/patients/p1/personal-reminders',
      (_) => FakeResponse(200, items([reminderJson(shared: true)])),
    );

    final reminder = (await repository.sharedReminders('p1')).single;

    expect(reminder.sharedWithDoctors, isTrue);
  });

  test('occurrences: sends UTC range; parses status and window', () async {
    backend.on(
      'GET',
      '/me/occurrences',
      (_) => FakeResponse(
        200,
        occurrenceListJson([
          occurrenceJson(at: dose),
          occurrenceJson(
            sourceType: 'personal_reminder',
            sourceId: 'r1',
            name: 'Vitamin D',
            at: dose.add(const Duration(hours: 6)),
            status: 'taken',
            respondedAt: '2026-12-18T12:05:00Z',
            sourceState: 'deleted',
          ),
        ]),
      ),
    );

    final list = await repository.occurrences(
      DateTime.utc(2026, 12, 17, 22),
      DateTime.utc(2026, 12, 18, 22),
    );

    expect(backend.calls('/me/occurrences').single.queryParameters, {
      'from': '2026-12-17T22:00:00.000Z',
      'to': '2026-12-18T22:00:00.000Z',
    });
    expect(list.timezone, 'Africa/Cairo');
    final [medication, reminder] = list.items;
    expect(medication.isPrescribed, isTrue);
    expect(medication.status, OccurrenceStatus.due);
    expect(medication.scheduledAt, dose);
    expect(medication.opensAt, dose.subtract(const Duration(hours: 1)));
    expect(medication.closesAt, dose.add(const Duration(hours: 24)));
    expect(medication.key, 'doctor_medication:m1:2026-12-18T06:00:00.000Z');
    expect(reminder.isPrescribed, isFalse);
    expect(reminder.status, OccurrenceStatus.taken);
    expect(reminder.respondedAt, DateTime.utc(2026, 12, 18, 12, 5));
    expect(reminder.sourceState, SourceState.deleted);
  });

  test('canAnswerAt follows the answer window, status and source', () {
    final due = Occurrence.fromJson(occurrenceJson(at: dose));
    final answered = Occurrence.fromJson(
      occurrenceJson(at: dose, status: 'taken'),
    );
    final deleted = Occurrence.fromJson(
      occurrenceJson(at: dose, sourceState: 'deleted'),
    );
    final stopped = Occurrence.fromJson(
      occurrenceJson(at: dose, sourceState: 'stopped'),
    );

    expect(due.canAnswerAt(dose.subtract(const Duration(hours: 2))), isFalse);
    expect(due.canAnswerAt(dose.subtract(const Duration(hours: 1))), isTrue);
    expect(due.canAnswerAt(dose.add(const Duration(hours: 24))), isTrue);
    expect(due.canAnswerAt(dose.add(const Duration(hours: 25))), isFalse);
    expect(answered.canAnswerAt(dose), isFalse);
    expect(deleted.canAnswerAt(dose), isFalse);
    // An earlier dose of a stopped medication can still be answered.
    expect(stopped.canAnswerAt(dose), isTrue);
  });

  test('an answer sends the occurrence and the operation id', () async {
    backend.on(
      'POST',
      '/adherence/medications',
      (_) => FakeResponse(201, answerJson(at: dose)),
    );
    final occurrence = Occurrence.fromJson(occurrenceJson(at: dose));

    final answer = await repository.recordAnswer(
      occurrence,
      AnswerResponse.taken,
      clientOperationId: 'op1',
    );

    expect(backend.calls('/adherence/medications').single.data, {
      'source_type': 'doctor_medication',
      'source_id': 'm1',
      'scheduled_at': '2026-12-18T06:00:00.000Z',
      'response': 'taken',
      'client_operation_id': 'op1',
    });
    expect(answer.response, AnswerResponse.taken);
    expect(answer.scheduledAt, dose);
  });

  test('a repeated answer (200) is accepted like a new one', () async {
    backend.on(
      'POST',
      '/adherence/medications',
      (_) => FakeResponse(200, answerJson(at: dose, response: 'skipped')),
    );
    final occurrence = Occurrence.fromJson(occurrenceJson(at: dose));

    final answer = await repository.recordAnswer(
      occurrence,
      AnswerResponse.skipped,
      clientOperationId: 'op1',
    );

    expect(answer.response, AnswerResponse.skipped);
  });

  test('already_answered (409) becomes an ApiError with the code', () async {
    backend.on(
      'POST',
      '/adherence/medications',
      (_) => FakeResponse.error(409, 'already_answered', {
        'existing': answerJson(at: dose),
      }),
    );
    final occurrence = Occurrence.fromJson(occurrenceJson(at: dose));

    await expectLater(
      repository.recordAnswer(
        occurrence,
        AnswerResponse.taken,
        clientOperationId: 'op2',
      ),
      throwsA(
        isA<ApiError>()
            .having((e) => e.code, 'code', 'already_answered')
            .having((e) => e.statusCode, 'status', 409),
      ),
    );
  });

  test('adherence summary keeps the counts separate', () async {
    backend.on(
      'GET',
      '/patients/p1/adherence',
      (_) => FakeResponse(
        200,
        adherenceJson(
          days: 30,
          totals: countsJson(taken: 17, skipped: 4, notRecorded: 5, due: 4),
          bySource: [
            sourceSummaryJson(taken: 10, notRecorded: 2),
            sourceSummaryJson(
              sourceType: 'personal_reminder',
              sourceId: 'r1',
              name: 'Vitamin D',
              sourceState: 'deleted',
              taken: 7,
            ),
          ],
          items: [occurrenceJson(at: dose, status: 'not_recorded')],
        ),
      ),
    );

    final summary = await repository.adherence('p1', days: 30);

    expect(backend.calls('/patients/p1/adherence').single.queryParameters, {
      'days': 30,
    });
    expect(summary.days, 30);
    expect(summary.totals.taken, 17);
    expect(summary.totals.skipped, 4);
    expect(summary.totals.notRecorded, 5);
    expect(summary.totals.due, 4);
    expect(summary.bySource.first.isPrescribed, isTrue);
    expect(summary.bySource.last.isPrescribed, isFalse);
    expect(summary.bySource.last.sourceState, SourceState.deleted);
    expect(summary.items.single.status, OccurrenceStatus.notRecorded);
  });

  test('M4 error codes have their own messages in both languages', () {
    for (final l10n in [AppLocalizationsEn(), AppLocalizationsAr()]) {
      final unknown = errorMessage(l10n, const ApiError('something_else'));
      for (final code in [
        'not_prescriber',
        'medication_stopped',
        'medication_not_found',
        'reminder_not_found',
        'end_date_in_past',
        'already_answered',
        'outside_answer_window',
        'not_an_occurrence',
        'source_not_found',
      ]) {
        expect(
          errorMessage(l10n, ApiError(code)),
          isNot(unknown),
          reason: code,
        );
      }
    }
  });
}
