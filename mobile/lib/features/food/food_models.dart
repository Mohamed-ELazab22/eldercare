/// Food check-in (M11, ADR-037).
///
/// The patient's shapes carry no medicine, no level and no result: only which
/// chips get the one calm line. The doctor's food log carries the plain diary
/// and, separately, the DDInter rows with the shared medicines.
library;

DateTime _date(Object? value) => DateTime.parse(value as String);

class FoodChip {
  const FoodChip({
    required this.key,
    required this.kind,
    required this.labelEn,
    required this.labelAr,
    this.examplesEn = '',
    this.examplesAr = '',
  });

  final String key;

  /// checked (compared with DDInter), diary (logged only) or other.
  final String kind;
  final String labelEn;
  final String labelAr;
  final String examplesEn;
  final String examplesAr;

  bool get isOther => kind == 'other';

  String label(String languageCode) => languageCode == 'ar' ? labelAr : labelEn;

  String examples(String languageCode) =>
      languageCode == 'ar' ? examplesAr : examplesEn;

  factory FoodChip.fromJson(Map<String, dynamic> json) => FoodChip(
    key: json['key'] as String,
    kind: json['kind'] as String,
    labelEn: json['label_en'] as String,
    labelAr: json['label_ar'] as String,
    examplesEn: json['examples_en'] as String? ?? '',
    examplesAr: json['examples_ar'] as String? ?? '',
  );
}

class FoodCheckin {
  const FoodCheckin({
    required this.date,
    required this.chipKeys,
    required this.noneOfThese,
    this.otherText,
  });

  final DateTime date;
  final List<String> chipKeys;
  final bool noneOfThese;
  final String? otherText;

  factory FoodCheckin.fromJson(Map<String, dynamic> json) => FoodCheckin(
    date: _date(json['date']),
    chipKeys: [for (final k in json['chip_keys'] as List) k as String],
    noneOfThese: json['none_of_these'] as bool,
    otherText: json['other_text'] as String?,
  );
}

class FoodToday {
  const FoodToday({
    required this.date,
    required this.checkin,
    required this.alcoholAsked,
  });

  final DateTime date;
  final FoodCheckin? checkin;

  /// The one-time alcohol question was answered or skipped.
  final bool alcoholAsked;

  factory FoodToday.fromJson(Map<String, dynamic> json) => FoodToday(
    date: _date(json['date']),
    checkin: json['checkin'] == null
        ? null
        : FoodCheckin.fromJson(json['checkin'] as Map<String, dynamic>),
    alcoholAsked: json['alcohol_asked'] as bool,
  );
}

class FoodSaved {
  const FoodSaved({required this.checkin, required this.noticeChipKeys});

  final FoodCheckin checkin;

  /// Chips that get the calm line (a Major with one of the medicines).
  final List<String> noticeChipKeys;

  factory FoodSaved.fromJson(Map<String, dynamic> json) => FoodSaved(
    checkin: FoodCheckin.fromJson(json['checkin'] as Map<String, dynamic>),
    noticeChipKeys: [
      for (final k in json['notice_chip_keys'] as List) k as String,
    ],
  );
}

/// yes, no or prefer_not (skipped); null when never asked.
class FoodSettings {
  const FoodSettings({required this.alcohol, this.notice = false});

  final String? alcohol;
  final bool notice;

  factory FoodSettings.fromJson(Map<String, dynamic> json) => FoodSettings(
    alcohol: json['alcohol'] as String?,
    notice: json['notice'] as bool? ?? false,
  );
}

// --- the doctor's view ------------------------------------------------------

class DiaryItem {
  const DiaryItem({
    required this.key,
    required this.labelEn,
    required this.labelAr,
    this.otherText,
  });

  final String key;
  final String labelEn;
  final String labelAr;
  final String? otherText;

  String label(String languageCode) => languageCode == 'ar' ? labelAr : labelEn;

  factory DiaryItem.fromJson(Map<String, dynamic> json) => DiaryItem(
    key: json['key'] as String,
    labelEn: json['label_en'] as String,
    labelAr: json['label_ar'] as String,
    otherText: json['other_text'] as String?,
  );
}

class DiaryDay {
  const DiaryDay({
    required this.date,
    required this.answered,
    this.noneOfThese = false,
    this.items = const [],
  });

  final DateTime date;
  final bool answered;
  final bool noneOfThese;
  final List<DiaryItem> items;

  factory DiaryDay.fromJson(Map<String, dynamic> json) => DiaryDay(
    date: _date(json['date']),
    answered: json['status'] == 'answered',
    noneOfThese: json['none_of_these'] as bool? ?? false,
    items: [
      for (final i in json['items'] as List? ?? const [])
        DiaryItem.fromJson(i as Map<String, dynamic>),
    ],
  );
}

class FoodMedicine {
  const FoodMedicine({
    required this.kind,
    required this.name,
    this.patientReported = false,
  });

  final String kind;
  final String name;

  /// A personal reminder the patient shared: "patient-reported, unverified".
  final bool patientReported;

  factory FoodMedicine.fromJson(Map<String, dynamic> json) => FoodMedicine(
    kind: json['kind'] as String,
    name: json['name'] as String,
    patientReported: json['verification'] == 'patient_reported_unverified',
  );
}

class KnownFoodInteraction {
  const KnownFoodInteraction({
    required this.foodKey,
    required this.foodLabelEn,
    required this.foodLabelAr,
    required this.fromSettings,
    required this.ddinterFoodItem,
    required this.medicine,
    required this.ingredient,
    required this.severity,
    required this.sourceVersion,
    required this.dates,
    this.mechanism,
    this.management,
  });

  final String foodKey;
  final String foodLabelEn;
  final String foodLabelAr;
  final bool fromSettings;
  final String ddinterFoodItem;
  final FoodMedicine medicine;
  final String ingredient;

  /// major, moderate, minor or unknown.
  final String severity;
  final String sourceVersion;
  final List<DateTime> dates;
  final String? mechanism;
  final String? management;

  String foodLabel(String languageCode) =>
      languageCode == 'ar' ? foodLabelAr : foodLabelEn;

  factory KnownFoodInteraction.fromJson(Map<String, dynamic> json) =>
      KnownFoodInteraction(
        foodKey: json['food_key'] as String,
        foodLabelEn: json['food_label_en'] as String,
        foodLabelAr: json['food_label_ar'] as String,
        fromSettings: json['from_settings'] as bool,
        ddinterFoodItem: json['ddinter_food_item'] as String,
        medicine: FoodMedicine.fromJson(
          json['medicine'] as Map<String, dynamic>,
        ),
        ingredient: json['ingredient'] as String,
        severity: json['severity'] as String,
        sourceVersion: json['source_version'] as String,
        dates: [for (final d in json['dates'] as List) _date(d)],
        mechanism: json['mechanism'] as String?,
        management: json['management'] as String?,
      );
}

class FoodLog {
  const FoodLog({
    required this.alcohol,
    required this.diary,
    required this.interactions,
    required this.medicinesWithoutFoodData,
  });

  /// The one-time answer: yes, no, prefer_not, or null (never asked).
  final String? alcohol;
  final List<DiaryDay> diary;
  final List<KnownFoodInteraction> interactions;
  final List<FoodMedicine> medicinesWithoutFoodData;

  factory FoodLog.fromJson(Map<String, dynamic> json) => FoodLog(
    alcohol: json['alcohol'] as String?,
    diary: [
      for (final d in json['diary'] as List)
        DiaryDay.fromJson(d as Map<String, dynamic>),
    ],
    interactions: [
      for (final i in json['interactions'] as List)
        KnownFoodInteraction.fromJson(i as Map<String, dynamic>),
    ],
    medicinesWithoutFoodData: [
      for (final m in json['medicines_without_food_data'] as List)
        FoodMedicine.fromJson(m as Map<String, dynamic>),
    ],
  );
}
