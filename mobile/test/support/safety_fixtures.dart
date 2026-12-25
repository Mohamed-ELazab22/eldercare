/// Synthetic catalog and safety-check JSON, as the backend returns it.
library;

Map<String, dynamic> productJson({
  String id = 'cat-cordarone',
  String kind = 'brand',
  String name = 'Cordarone',
  String? nameAr = 'كوردارون',
  String? strength = '200 mg',
  String? form = 'tablet',
  List<String> ingredients = const ['Amiodarone'],
}) => {
  'id': id,
  'product_code': 'EG-012',
  'kind': kind,
  'display_name': name,
  'brand_name_en': kind == 'brand' ? name : null,
  'brand_name_ar': nameAr,
  'strength': strength,
  'dosage_form': form,
  'ingredients': ingredients,
  'source_reference': kind == 'brand' ? 'team-verified' : 'DDInter',
};

Map<String, dynamic> genericJson({
  String id = 'cat-amiodarone',
  String name = 'Amiodarone',
}) => productJson(
  id: id,
  kind: 'generic',
  name: name,
  nameAr: null,
  strength: null,
  form: null,
  ingredients: [name],
);

Map<String, dynamic> matchJson(
  Map<String, dynamic> product, {
  bool confident = false,
}) => {...product, 'score': confident ? 100.0 : 80.0, 'confident': confident};

/// Marevan (warfarin), prescribed by another doctor.
Map<String, dynamic> existingJson({
  String id = 'm2',
  String name = 'Marevan',
  List<String> ingredients = const ['Warfarin'],
  String prescriber = 'Dr. Omar Hassan',
}) => {
  'kind': 'doctor_medication',
  'id': id,
  'name': name,
  'dosage': '1 tablet',
  'status': 'active',
  'prescriber': prescriber,
  'product_code': ingredients.isEmpty ? null : 'EG-020',
  'ingredients': ingredients,
};

Map<String, dynamic> sharedReminderRefJson({
  String name = 'Vitamin D',
  List<String> ingredients = const ['Vitamin D'],
}) => {
  'kind': 'personal_reminder',
  'id': 'r1',
  'name': name,
  'verification': 'patient_reported_unverified',
  'product_code': null,
  'ingredients': ingredients,
};

Map<String, dynamic> findingJson({
  String type = 'interaction',
  String? severity = 'major',
  String proposed = 'Amiodarone',
  String existing = 'Warfarin',
  Map<String, dynamic>? medication,
}) => {
  'finding_type': type,
  'proposed_ingredient': proposed,
  'existing_ingredient': existing,
  'existing_medication': medication ?? existingJson(),
  'severity': severity,
  'source': type == 'interaction' ? 'ddinter' : 'catalog',
  'source_version': type == 'interaction'
      ? 'DDInter downloads retrieved 2026-12-18 (abc123)'
      : 'brand list def456',
};

Map<String, dynamic> notCoveredJson({
  String proposed = 'Amiodarone',
  String existing = 'Vitamin D',
  Map<String, dynamic>? medication,
}) => {
  'reason': 'not_covered',
  'existing': medication ?? sharedReminderRefJson(),
  'proposed_ingredient': proposed,
  'existing_ingredient': existing,
};

Map<String, dynamic> aiWarningJson({
  String proposed = 'Amiodarone',
  String existing = 'Vitamin D',
}) => {
  'label': 'AI warning, unverified',
  'text': 'server text that the app never shows',
  'proposed_ingredient': proposed,
  'existing_ingredient': existing,
  'existing': sharedReminderRefJson(),
  'model_id': 'fake',
  'prompt_version': 'v1',
};

/// The status follows the server's rule: findings, else incomplete when
/// there are gaps, else no_findings.
Map<String, dynamic> checkJson({
  String id = 'c1',
  Map<String, dynamic>? proposed,
  List<Map<String, dynamic>> findings = const [],
  List<Map<String, dynamic>> gaps = const [],
  List<Map<String, dynamic>> aiWarnings = const [],
  List<Map<String, dynamic>>? compared,
  String decision = 'pending',
}) => {
  'id': id,
  'patient_id': 'p1',
  'kind': 'new_medication',
  'target_medication_id': null,
  'proposed':
      proposed ??
      {
        'kind': 'catalog_product',
        'product_id': 'cat-cordarone',
        'product_code': 'EG-012',
        'name': 'Cordarone',
        'strength': '200 mg',
        'ingredients': ['Amiodarone'],
      },
  'compared': compared ?? [existingJson()],
  'status': findings.isNotEmpty
      ? 'findings'
      : gaps.isNotEmpty
      ? 'incomplete'
      : 'no_findings',
  'has_coverage_gaps': gaps.isNotEmpty,
  'findings': findings,
  'coverage_gaps': gaps,
  'ai_warnings': aiWarnings,
  'reason_required': findings.any((f) => f['severity'] == 'major'),
  'source_versions': {'ddinter_downloads': 'v', 'egypt_brand_list': 'v'},
  'decision': decision,
  'decision_reason': null,
  'created_at': '2026-12-18T12:00:00Z',
  'decided_at': decision == 'pending' ? null : '2026-12-18T12:01:00Z',
  'used_at': null,
  'valid_until': '2026-12-18T12:30:00Z',
};

/// The allergy reference the server sends (ADR-034).
Map<String, dynamic> allergyRefJson({String allergen = 'Aspirin'}) => {
  'kind': 'allergy',
  'id': 'al-1',
  'allergen': allergen,
  'severity': 'severe',
};

/// An ingredient whose name matches an allergy in the patient's record.
Map<String, dynamic> allergyFindingJson({
  String proposed = 'Acetylsalicylic acid',
  String allergen = 'Aspirin',
}) => {
  'finding_type': 'allergy',
  'proposed_ingredient': proposed,
  'existing_ingredient': allergen,
  'existing_medication': allergyRefJson(allergen: allergen),
  'severity': 'major',
  'source': 'patient_record',
  'source_version': 'brand list def456',
};

/// An allergy gap: `allergy_not_matched` or `allergy_not_checked`.
Map<String, dynamic> allergyGapJson({
  String reason = 'allergy_not_matched',
  String allergen = 'حساسية من البنسلين',
}) => {'reason': reason, 'allergy': allergyRefJson(allergen: allergen)};
