import 'package:dio/dio.dart';
import 'package:eldercare/core/api/api_error.dart';
import 'package:eldercare/core/api/error_messages.dart';
import 'package:eldercare/features/medications/medications_repository.dart';
import 'package:eldercare/features/safety/safety_models.dart';
import 'package:eldercare/features/safety/safety_repository.dart';
import 'package:eldercare/l10n/app_localizations_ar.dart';
import 'package:eldercare/l10n/app_localizations_en.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/fake_backend.dart';
import '../../support/medications_fixtures.dart';
import '../../support/safety_fixtures.dart';

const _checks = '/patients/p1/safety-checks';

void main() {
  late FakeBackend backend;
  late SafetyRepository repository;
  late MedicationsRepository medications;

  setUp(() {
    backend = FakeBackend();
    final dio = Dio(BaseOptions(baseUrl: 'http://test'))
      ..httpClientAdapter = backend;
    repository = SafetyRepository(dio);
    medications = MedicationsRepository(dio);
  });

  test('search sends the name and reads brand and generic results', () async {
    backend.on(
      'GET',
      '/catalog/search',
      (_) => FakeResponse(200, {
        'query': 'x',
        'items': [
          matchJson(productJson(), confident: true),
          matchJson(genericJson()),
        ],
      }),
    );

    final [brand, generic] = await repository.search('كوردارون');

    expect(backend.requests.single.queryParameters, {'q': 'كوردارون'});
    expect(brand.confident, isTrue);
    expect(brand.item.isBrand, isTrue);
    expect(brand.item.brandNameAr, 'كوردارون');
    expect(brand.item.strength, '200 mg');
    expect(brand.item.ingredients, ['Amiodarone']);
    expect(generic.confident, isFalse);
    expect(generic.item.isBrand, isFalse);
    expect(generic.item.strength, isNull);
  });

  test('suggest sends only the typed name', () async {
    backend.on(
      'POST',
      '/catalog/suggest',
      (_) => FakeResponse(200, {
        'query': 'x',
        'available': false,
        'label': 'AI suggestion',
        'items': <Object>[],
      }),
    );

    final result = await repository.suggest('cordaron');

    expect(backend.requests.single.data, {'query': 'cordaron'});
    expect(result.available, isFalse);
    expect(result.items, isEmpty);
  });

  test('run a check for a product, for free text, and for a link', () async {
    backend.on('POST', _checks, (_) => FakeResponse(201, checkJson()));
    final item = CatalogItem.fromJson(productJson());

    await repository.runCheck('p1', CatalogChoice(item));
    await repository.runCheck('p1', const FreeTextChoice('Herbal mix'));
    await repository.runCheck(
      'p1',
      CatalogChoice(item),
      linkMedicationId: 'm1',
    );

    expect(
      [for (final r in backend.requests) r.data],
      [
        {'catalog_product_id': 'cat-cordarone'},
        {'entered_name': 'Herbal mix'},
        {'catalog_product_id': 'cat-cordarone', 'medication_id': 'm1'},
      ],
    );
  });

  test(
    'reads findings, gaps, AI warnings and the compared medicines',
    () async {
      backend.on(
        'POST',
        _checks,
        (_) => FakeResponse(
          201,
          checkJson(
            compared: [existingJson(), sharedReminderRefJson()],
            findings: [
              findingJson(),
              findingJson(severity: 'unknown', existing: 'Metformin'),
              findingJson(type: 'same_ingredient', severity: null),
              allergyFindingJson(),
            ],
            gaps: [
              notCoveredJson(),
              {
                'reason': 'ingredient_not_in_source',
                'existing': existingJson(),
                'proposed_ingredient': 'A',
                'existing_ingredient': 'B',
                'missing': ['B'],
              },
              {
                'reason': 'unmapped_medication',
                'proposed': {'kind': 'free_text', 'name': 'Herbal mix'},
              },
              {'reason': 'a_future_reason', 'existing': existingJson()},
              allergyGapJson(),
              allergyGapJson(reason: 'allergy_not_checked'),
              {'reason': 'allergies_not_shared'},
            ],
            aiWarnings: [aiWarningJson()],
          ),
        ),
      );

      final check = await repository.runCheck('p1', const FreeTextChoice('x'));

      expect(check.status, CheckStatus.findings);
      expect(check.reasonRequired, isTrue);
      expect(check.decision, CheckDecision.pending);
      expect(check.compared.first.prescriber, 'Dr. Omar Hassan');
      expect(check.compared.last.isReminder, isTrue);

      final [major, unknown, same, allergy] = check.findings;
      expect(major.severity, Severity.major);
      expect(major.fromDdinter, isTrue);
      expect(major.existing!.name, 'Marevan');
      expect(unknown.severity, Severity.unknown);
      expect(same.isSameIngredient, isTrue);
      expect(same.severity, isNull);
      expect(same.fromDdinter, isFalse);
      expect(allergy.isAllergy, isTrue);
      expect(allergy.allergen, 'Aspirin');
      expect(allergy.existing, isNull);
      expect(allergy.severity, Severity.major);
      expect(allergy.fromDdinter, isFalse);

      expect(
        [for (final g in check.gaps) g.reason],
        [
          GapReason.notCovered,
          GapReason.ingredientNotInSource,
          GapReason.unmappedMedication,
          GapReason.other,
          GapReason.allergyNotMatched,
          GapReason.allergyNotChecked,
          GapReason.allergiesNotShared,
        ],
      );
      expect(check.gaps[4].allergen, 'حساسية من البنسلين');
      expect(check.gaps[6].allergen, isNull);
      expect(check.gaps[1].missing, ['B']);
      expect(check.gaps[2].existing, isNull);
      expect(check.aiWarnings.single.existingIngredient, 'Vitamin D');
    },
  );

  group('decide', () {
    test('sends the decision and the reason', () async {
      backend.on(
        'POST',
        '$_checks/c1/decision',
        (_) => FakeResponse(200, checkJson(decision: 'proceeded')),
      );

      await repository.decide(
        'p1',
        'c1',
        CheckDecision.proceeded,
        reason: 'INR monitored',
      );
      final plain = await repository.decide(
        'p1',
        'c1',
        CheckDecision.proceeded,
      );

      expect(backend.requests.first.data, {
        'decision': 'proceeded',
        'reason': 'INR monitored',
      });
      expect(backend.requests.last.data, {'decision': 'proceeded'});
      expect(plain.decision, CheckDecision.proceeded);
    });

    test('a decision already saved with a lost answer counts', () async {
      backend
        ..on(
          'POST',
          '$_checks/c1/decision',
          (_) => FakeResponse.error(409, 'safety_check_decided'),
        )
        ..on(
          'GET',
          '$_checks/c1',
          (_) => FakeResponse(200, checkJson(decision: 'proceeded')),
        );

      final check = await repository.decide(
        'p1',
        'c1',
        CheckDecision.proceeded,
      );
      expect(check.decision, CheckDecision.proceeded);

      // Another decision than the saved one is still an error.
      await expectLater(
        repository.decide('p1', 'c1', CheckDecision.cancelled),
        throwsA(
          isA<ApiError>().having((e) => e.code, 'code', 'safety_check_decided'),
        ),
      );
    });
  });

  test('link-product sends the product and the check', () async {
    backend.on(
      'POST',
      '/patients/p1/medications/m1/link-product',
      (_) => FakeResponse(200, medicationJson(product: productJson())),
    );

    final linked = await medications.linkProduct(
      'p1',
      'm1',
      productId: 'cat-cordarone',
      checkId: 'c1',
    );

    expect(backend.requests.single.data, {
      'catalog_product_id': 'cat-cordarone',
      'safety_check_id': 'c1',
    });
    expect(linked.product!.displayName, 'Cordarone');
    expect(linked.canLink('doc1'), isFalse);
  });

  test('only the prescriber of a free-text medication may link it', () async {
    backend.on(
      'GET',
      '/patients/p1/medications',
      (_) => FakeResponse(200, {
        'items': [medicationJson(), medicationJson(state: 'stopped')],
      }),
    );

    final [active, stopped] = await medications.medications('p1');

    expect(active.canLink('doc1'), isTrue);
    expect(active.canLink('doc2'), isFalse);
    expect(stopped.canLink('doc1'), isFalse);
  });

  test('every new error code has its own message in both languages', () {
    for (final l10n in [AppLocalizationsEn(), AppLocalizationsAr()]) {
      for (final code in [
        'product_not_found',
        'medication_already_linked',
        'reason_required',
        'safety_check_stale',
        'safety_check_not_found',
        'safety_check_decided',
      ]) {
        expect(
          errorMessage(l10n, ApiError(code)),
          isNot(l10n.errorUnknown),
          reason: code,
        );
      }
    }
  });
}
