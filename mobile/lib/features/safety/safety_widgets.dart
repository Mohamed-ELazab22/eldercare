import 'package:material_ui/material_ui.dart';

import '../../core/text/bidi.dart';
import '../../l10n/app_localizations.dart';
import 'safety_models.dart';

/// "Cordarone 200 mg". In Arabic, the Arabic brand name when there is one.
String productTitle(BuildContext context, CatalogItem item) {
  final arabic = Localizations.localeOf(context).languageCode == 'ar';
  final name = arabic ? item.brandNameAr ?? item.displayName : item.displayName;
  return medicineTitle(name, item.strength, arabic: arabic);
}

/// Strength units in Arabic, for Arabic screens ("1000 mg" → «1000 مجم»).
const _arabicUnits = {
  'mcg': 'ميكروجرام',
  'mg': 'مجم',
  'IU': 'وحدة دولية',
  'ml': 'مل',
  'g': 'جم',
  'l': 'لتر',
};

/// A catalog strength in the screen's language: on Arabic screens the units
/// are Arabic ("5 mg/160 mg" → «5 مجم/160 مجم»); the numbers stay.
String strengthText(String strength, {required bool arabic}) => arabic
    ? strength.replaceAllMapped(
        RegExp(r'(?<![A-Za-z])(mcg|mg|IU|ml|g|l)(?![A-Za-z])'),
        (m) => _arabicUnits[m[1]]!,
      )
    : strength;

/// Name and strength form one block that follows the name's direction, so an
/// English name on an Arabic screen still reads "Cordarone 200 mg". With
/// Arabic units the strength reads right to left («1000 مجم»).
String medicineTitle(String name, String? strength, {bool arabic = false}) {
  if (strength == null) return isolatedPart(name);
  final text = strengthText(strength, arabic: arabic);
  final part = arabic ? isolatedPart(text) : ltrPart(text);
  return isolatedPart('$name $part');
}

/// A catalog dosage form in the screen's language ("film-coated tablet" /
/// «قرص مغلّف»). A form the strings do not know is shown as the catalog
/// writes it, as one left-to-right block.
String dosageFormLabel(AppLocalizations l10n, String form) {
  final words = form.trim().toLowerCase().split(RegExp(r'[\s-]+'));
  final key = [
    words.first,
    for (final w in words.skip(1))
      if (w.isNotEmpty) '${w[0].toUpperCase()}${w.substring(1)}',
  ].join();
  return l10n.dosageFormName(key, ltrPart(form));
}

/// Ingredient names are always English, so the whole list is one
/// left-to-right block, also on Arabic screens.
String ingredientList(List<String> names) => ltrPart(names.join(' + '));

/// A catalog product: name and strength, the name in the other language,
/// brand or generic, form, and active ingredients.
class ProductSummary extends StatelessWidget {
  const ProductSummary({super.key, required this.item});
  final CatalogItem item;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final arabic = Localizations.localeOf(context).languageCode == 'ar';
    final otherName = arabic
        ? (item.brandNameAr == null ? null : item.displayName)
        : item.brandNameAr;
    final kind = item.isBrand
        ? l10n.medicineKindBrand
        : l10n.medicineKindGeneric;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          productTitle(context, item),
          style: Theme.of(context).textTheme.titleMedium,
        ),
        Text(
          [
            if (otherName != null) isolatedPart(otherName),
            kind,
            if (item.dosageForm != null)
              dosageFormLabel(l10n, item.dosageForm!),
          ].join(' · '),
        ),
        // For a generic entry the title already is the ingredient.
        if (item.isBrand)
          Text(l10n.activeIngredients(ingredientList(item.ingredients))),
      ],
    );
  }
}
