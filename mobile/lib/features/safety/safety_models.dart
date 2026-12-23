/// The medicine catalog and the Medication Safety Check (FR-038–FR-046).
///
/// The check runs on the server. The app only shows its result, and never
/// says that a combination of medicines is without risk (BR-009).
library;

// --- catalog (FR-038) ---------------------------------------------------------

/// A product of the brand list, or a generic entry (one active ingredient).
class CatalogItem {
  const CatalogItem({
    required this.id,
    required this.isBrand,
    required this.displayName,
    this.brandNameAr,
    this.strength,
    this.dosageForm,
    required this.ingredients,
  });

  final String id;
  final bool isBrand;

  /// The English brand name, or the ingredient name of a generic entry.
  final String displayName;
  final String? brandNameAr;
  final String? strength;
  final String? dosageForm;

  /// Ingredient names as DDInter writes them (always English).
  final List<String> ingredients;

  factory CatalogItem.fromJson(Map<String, dynamic> json) => CatalogItem(
    id: json['id'] as String,
    isBrand: json['kind'] == 'brand',
    displayName: json['display_name'] as String,
    brandNameAr: json['brand_name_ar'] as String?,
    strength: json['strength'] as String?,
    dosageForm: json['dosage_form'] as String?,
    ingredients: _strings(json['ingredients']),
  );
}

class CatalogMatch {
  const CatalogMatch({required this.item, required this.confident});

  final CatalogItem item;

  /// Only the first result can be confident. It is pre-selected, but the
  /// doctor still confirms it.
  final bool confident;

  factory CatalogMatch.fromJson(Map<String, dynamic> json) => CatalogMatch(
    item: CatalogItem.fromJson(json),
    confident: json['confident'] as bool,
  );
}

/// AI name suggestions (FR-045): catalog products only, shown apart from the
/// search results.
class CatalogSuggestions {
  const CatalogSuggestions({required this.available, required this.items});

  /// False when the server has no AI provider.
  final bool available;
  final List<CatalogItem> items;

  factory CatalogSuggestions.fromJson(Map<String, dynamic> json) =>
      CatalogSuggestions(
        available: json['available'] as bool,
        items: [
          for (final item in json['items'] as List)
            CatalogItem.fromJson(item as Map<String, dynamic>),
        ],
      );
}

/// What the user confirmed: a catalog product, or a name as typed (free text,
/// which has no known ingredients).
sealed class MedicineChoice {
  const MedicineChoice();
}

class CatalogChoice extends MedicineChoice {
  const CatalogChoice(this.item);
  final CatalogItem item;
}

class FreeTextChoice extends MedicineChoice {
  const FreeTextChoice(this.name);
  final String name;
}

// --- the check (FR-039–FR-044) ------------------------------------------------

enum CheckStatus {
  findings('findings'),
  noFindings('no_findings'),
  incomplete('incomplete');

  const CheckStatus(this.apiName);
  final String apiName;

  static CheckStatus fromApi(String value) =>
      values.firstWhere((s) => s.apiName == value);
}

/// DDInter's levels. [unknown]: the source lists the pair without a level.
enum Severity {
  major,
  moderate,
  minor,
  unknown;

  static Severity fromApi(String value) => values.byName(value);
}

/// Final once recorded, except [pending].
enum CheckDecision {
  pending,
  proceeded,
  modified,
  cancelled;

  static CheckDecision fromApi(String value) => values.byName(value);
}

/// One medicine as the check saw it (minimum fields only, NFR-009).
class CheckedMedicine {
  const CheckedMedicine({
    required this.name,
    this.strength,
    this.ingredients = const [],
    this.prescriber,
    this.isReminder = false,
  });

  final String name;
  final String? strength;
  final List<String> ingredients;
  final String? prescriber;

  /// A personal reminder the patient shares: patient-reported, unverified.
  final bool isReminder;

  factory CheckedMedicine.fromJson(Map<String, dynamic> json) =>
      CheckedMedicine(
        name: json['name'] as String,
        strength: json['strength'] as String?,
        ingredients: _strings(json['ingredients']),
        prescriber: json['prescriber'] as String?,
        isReminder: json['kind'] == 'personal_reminder',
      );
}

/// Something the data source lists: the same ingredient twice, or a DDInter
/// interaction pair.
class SafetyFinding {
  const SafetyFinding({
    required this.isSameIngredient,
    required this.proposedIngredient,
    required this.existingIngredient,
    required this.existing,
    this.severity,
    required this.fromDdinter,
    required this.sourceVersion,
  });

  final bool isSameIngredient;
  final String proposedIngredient;
  final String existingIngredient;
  final CheckedMedicine existing;

  /// Null for the same ingredient.
  final Severity? severity;

  /// DDInter, or otherwise the medicine catalog.
  final bool fromDdinter;
  final String sourceVersion;

  factory SafetyFinding.fromJson(Map<String, dynamic> json) => SafetyFinding(
    isSameIngredient: json['finding_type'] == 'same_ingredient',
    proposedIngredient: json['proposed_ingredient'] as String,
    existingIngredient: json['existing_ingredient'] as String,
    existing: CheckedMedicine.fromJson(
      json['existing_medication'] as Map<String, dynamic>,
    ),
    severity: json['severity'] == null
        ? null
        : Severity.fromApi(json['severity'] as String),
    fromDdinter: json['source'] == 'ddinter',
    sourceVersion: json['source_version'] as String,
  );
}

/// Why something could not be checked against the data.
enum GapReason {
  notCovered('not_covered'),
  ingredientNotInSource('ingredient_not_in_source'),
  unmappedMedication('unmapped_medication'),
  unlinkedSharedReminder('unlinked_shared_reminder'),

  /// A reason this app version does not know. The gap is still shown.
  other('');

  const GapReason(this.apiName);
  final String apiName;

  static GapReason fromApi(String value) =>
      values.firstWhere((r) => r.apiName == value, orElse: () => other);
}

/// "Not adequately covered by the data source — review manually". Shown
/// whatever the status is.
class CoverageGap {
  const CoverageGap({
    required this.reason,
    this.existing,
    this.proposedIngredient,
    this.existingIngredient,
    this.missing = const [],
  });

  final GapReason reason;

  /// Null when the gap is about the proposed medicine itself (free text).
  final CheckedMedicine? existing;
  final String? proposedIngredient;
  final String? existingIngredient;

  /// Ingredients the data source does not know.
  final List<String> missing;

  factory CoverageGap.fromJson(Map<String, dynamic> json) => CoverageGap(
    reason: GapReason.fromApi(json['reason'] as String),
    existing: json['existing'] == null
        ? null
        : CheckedMedicine.fromJson(json['existing'] as Map<String, dynamic>),
    proposedIngredient: json['proposed_ingredient'] as String?,
    existingIngredient: json['existing_ingredient'] as String?,
    missing: _strings(json['missing']),
  );
}

/// "AI warning, unverified" (FR-045a, ADR-027). Never a finding. Only the two
/// ingredient names are read: the app shows its own fixed text.
class AiWarning {
  const AiWarning({
    required this.proposedIngredient,
    required this.existingIngredient,
  });

  final String proposedIngredient;
  final String existingIngredient;

  factory AiWarning.fromJson(Map<String, dynamic> json) => AiWarning(
    proposedIngredient: json['proposed_ingredient'] as String,
    existingIngredient: json['existing_ingredient'] as String,
  );
}

class SafetyCheck {
  const SafetyCheck({
    required this.id,
    required this.proposed,
    required this.compared,
    required this.status,
    required this.findings,
    required this.gaps,
    required this.aiWarnings,
    required this.reasonRequired,
    required this.decision,
  });

  final String id;
  final CheckedMedicine proposed;
  final List<CheckedMedicine> compared;
  final CheckStatus status;
  final List<SafetyFinding> findings;
  final List<CoverageGap> gaps;
  final List<AiWarning> aiWarnings;

  /// Proceeding needs a written reason (a Major finding, FR-043).
  final bool reasonRequired;
  final CheckDecision decision;

  factory SafetyCheck.fromJson(Map<String, dynamic> json) => SafetyCheck(
    id: json['id'] as String,
    proposed: CheckedMedicine.fromJson(
      json['proposed'] as Map<String, dynamic>,
    ),
    compared: _objects(json['compared'], CheckedMedicine.fromJson),
    status: CheckStatus.fromApi(json['status'] as String),
    findings: _objects(json['findings'], SafetyFinding.fromJson),
    gaps: _objects(json['coverage_gaps'], CoverageGap.fromJson),
    aiWarnings: _objects(json['ai_warnings'], AiWarning.fromJson),
    reasonRequired: json['reason_required'] as bool,
    decision: CheckDecision.fromApi(json['decision'] as String),
  );
}

List<String> _strings(Object? value) => [
  for (final item in value as List? ?? const []) item as String,
];

List<T> _objects<T>(Object? value, T Function(Map<String, dynamic>) fromJson) =>
    [for (final item in value as List) fromJson(item as Map<String, dynamic>)];
