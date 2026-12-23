import 'package:material_ui/material_ui.dart';

import '../../core/text/bidi.dart';
import '../../l10n/app_localizations.dart';
import 'safety_models.dart';

/// "Cordarone 200 mg". In Arabic, the Arabic brand name when there is one.
String productTitle(BuildContext context, CatalogItem item) {
  final arabic = Localizations.localeOf(context).languageCode == 'ar';
  final name = arabic ? item.brandNameAr ?? item.displayName : item.displayName;
  return medicineTitle(name, item.strength);
}

/// Name and strength form one block that follows the name's direction, so an
/// English name on an Arabic screen still reads "Cordarone 200 mg".
String medicineTitle(String name, String? strength) =>
    isolatedPart(strength == null ? name : '$name ${ltrPart(strength)}');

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
            if (item.dosageForm != null) ltrPart(item.dosageForm!),
          ].join(' · '),
        ),
        // For a generic entry the title already is the ingredient.
        if (item.isBrand)
          Text(l10n.activeIngredients(ingredientList(item.ingredients))),
      ],
    );
  }
}
