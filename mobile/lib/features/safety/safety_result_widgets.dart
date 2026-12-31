import 'package:material_ui/material_ui.dart';

import '../../core/text/bidi.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_spacing.dart';
import '../../l10n/app_localizations.dart';
import '../medications/medication_widgets.dart' show IconLine;
import 'safety_models.dart';
import 'safety_widgets.dart';

/// The result of a check, top to bottom: the status with its fixed notes,
/// findings, pairs to review manually, AI warnings, what was compared, and
/// the sources.
///
/// Coverage gaps are shown whatever the status is (FR-042). No text here may
/// call a combination safe; the fixed note only denies it (BR-009).
List<Widget> safetyResult(BuildContext context, SafetyCheck check) {
  final l10n = AppLocalizations.of(context);
  return [
    Text(
      l10n.newMedicine(
        medicineTitle(
          check.proposed.name,
          check.proposed.strength,
          arabic: Localizations.localeOf(context).languageCode == 'ar',
        ),
      ),
      style: Theme.of(context).textTheme.titleLarge,
    ),
    if (check.proposed.isConfirmedIngredients)
      IconLine(
        key: const Key('proposed-confirmed-ingredients'),
        icon: Icons.fact_check_outlined,
        text: l10n.confirmedIngredientsLabel(
          ingredientList(check.proposed.ingredients),
        ),
      ),
    const SizedBox(height: 12),
    _StatusBanner(check: check),
    if (check.findings.isNotEmpty) ...[
      _Heading(l10n.findingsTitle),
      for (final (index, finding) in check.findings.indexed)
        _FindingCard(
          key: Key('finding-$index'),
          finding: finding,
          proposed: check.proposed,
        ),
    ],
    if (check.gaps.isNotEmpty) ...[
      _Heading(l10n.gapsTitle),
      for (final (index, gap) in check.gaps.indexed)
        _GapCard(key: Key('gap-$index'), gap: gap),
    ],
    for (final (index, warning) in check.aiWarnings.indexed)
      _AiWarningCard(key: Key('ai-warning-$index'), warning: warning),
    _Heading(l10n.comparedTitle),
    if (check.compared.isEmpty)
      IconLine(icon: Icons.info_outline, text: l10n.comparedNothing),
    for (final medicine in check.compared)
      _MedicineLine(medicine: medicine, text: isolatedPart(medicine.name)),
    IconLine(
      key: const Key('unshared-not-included'),
      icon: Icons.visibility_off_outlined,
      text: l10n.unsharedNotIncluded,
    ),
    const SizedBox(height: 16),
    const DataSourcesLine(),
  ];
}

/// Where the data comes from, with DDInter's licence (attribution).
class DataSourcesLine extends StatelessWidget {
  const DataSourcesLine({super.key});

  @override
  Widget build(BuildContext context) => IconLine(
    icon: Icons.source_outlined,
    text: AppLocalizations.of(context).dataSourcesLine,
  );
}

class _Heading extends StatelessWidget {
  const _Heading(this.text);
  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(top: 20, bottom: 8),
    child: Semantics(
      header: true,
      child: Text(text, style: Theme.of(context).textTheme.titleMedium),
    ),
  );
}

class _StatusBanner extends StatelessWidget {
  const _StatusBanner({required this.check});
  final SafetyCheck check;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    // "No findings" gets a neutral icon and colour, never a green tick.
    final (icon, color, title) = switch (check.status) {
      CheckStatus.findings => (
        Icons.warning_amber_outlined,
        check.reasonRequired ? AppColors.alert : AppColors.warning,
        l10n.checkStatusFindings,
      ),
      CheckStatus.incomplete => (
        Icons.rule,
        AppColors.warning,
        l10n.checkStatusIncomplete,
      ),
      CheckStatus.noFindings => (
        Icons.info_outline,
        AppColors.text,
        l10n.checkStatusNoFindings,
      ),
    };
    return Semantics(
      liveRegion: true,
      child: Container(
        key: const Key('check-status'),
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(
          color: AppColors.surface,
          borderRadius: BorderRadius.circular(12),
          border: Border.all(color: color, width: 2),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            IconLine(icon: icon, color: color, bold: true, text: title),
            if (check.status == CheckStatus.findings && check.gaps.isNotEmpty)
              IconLine(
                key: const Key('findings-with-gaps'),
                icon: Icons.rule,
                bold: true,
                text: l10n.checkStatusFindingsWithGaps,
              ),
            const SizedBox(height: 8),
            Text(l10n.noFindingsNote, key: const Key('no-findings-note')),
          ],
        ),
      ),
    );
  }
}

/// One medicine the patient already takes: its name, then who prescribed it
/// or that the patient reported it.
class _MedicineLine extends StatelessWidget {
  const _MedicineLine({required this.medicine, required this.text});
  final CheckedMedicine medicine;
  final String text;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final origin = medicine.isReminder
        ? l10n.patientReportedUnverified
        : medicine.prescriber == null
        ? null
        : l10n.prescribedBy(isolatedPart(medicine.prescriber!));
    final confirmedBy = medicine.ingredientsConfirmedBy;
    final lines = [
      text,
      ?origin,
      if (confirmedBy != null) ...[
        l10n.activeIngredients(ingredientList(medicine.ingredients)),
        l10n.ingredientsConfirmedBy(isolatedPart(confirmedBy)),
      ],
    ];
    return IconLine(
      icon: medicine.isReminder ? Icons.alarm : Icons.medication_outlined,
      text: lines.join('\n'),
    );
  }
}

class _FindingCard extends StatelessWidget {
  const _FindingCard({
    super.key,
    required this.finding,
    required this.proposed,
  });

  final SafetyFinding finding;
  final CheckedMedicine proposed;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final existing = finding.existing;
    final severity = switch (finding.severity) {
      // An allergy is not a DDInter level: it is handled like Major.
      Severity.major when finding.isAllergy => (
        Icons.dangerous_outlined,
        AppColors.alert,
        l10n.allergyHandledAsMajor,
      ),
      Severity.major => (
        Icons.dangerous_outlined,
        AppColors.alert,
        l10n.severityMajor,
      ),
      Severity.moderate => (
        Icons.warning_amber_outlined,
        AppColors.warning,
        l10n.severityModerate,
      ),
      Severity.minor => (
        Icons.info_outline,
        AppColors.text,
        l10n.severityMinor,
      ),
      Severity.unknown => (
        Icons.help_outline,
        AppColors.warning,
        l10n.severityUnknown,
      ),
      null => null,
    };
    final version = ltrPart(finding.sourceVersion);
    return Card(
      margin: const EdgeInsets.only(bottom: AppSpace.cardGap),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(switch (finding.kind) {
              FindingKind.sameIngredient => l10n.findingSameIngredient,
              FindingKind.interaction => l10n.findingInteraction,
              FindingKind.allergy => l10n.findingAllergy,
              FindingKind.duplication => l10n.findingDuplication,
            }, style: Theme.of(context).textTheme.titleMedium),
            if (finding.isDuplication) ...[
              IconLine(
                key: const Key('finding-drug-class'),
                icon: Icons.category_outlined,
                bold: true,
                text: l10n.duplicationClass(ltrPart(finding.drugClass ?? '')),
              ),
              Text(l10n.duplicationNoLevel),
            ],
            if (severity case (final icon, final color, final text))
              IconLine(icon: icon, color: color, bold: true, text: text),
            IconLine(
              icon: Icons.add_circle_outline,
              text: l10n.newMedicine(
                medicineTitle(
                  proposed.name,
                  proposed.strength,
                  arabic: Localizations.localeOf(context).languageCode == 'ar',
                ),
              ),
            ),
            if (existing != null)
              _MedicineLine(
                medicine: existing,
                text: l10n.existingMedicine(isolatedPart(existing.name)),
              ),
            if (finding.allergen case final allergen?)
              IconLine(
                key: const Key('finding-allergen'),
                icon: Icons.no_food_outlined,
                text: l10n.recordedAllergy(isolatedPart(allergen)),
              ),
            IconLine(
              icon: Icons.science_outlined,
              text: finding.isAllergy
                  ? l10n.allergyIngredientMatch(
                      ltrPart(finding.proposedIngredient),
                    )
                  : finding.isSameIngredient
                  ? l10n.sharedIngredient(ltrPart(finding.proposedIngredient))
                  : l10n.activeIngredients(
                      ingredientList([
                        finding.proposedIngredient,
                        finding.existingIngredient,
                      ]),
                    ),
            ),
            IconLine(
              icon: Icons.source_outlined,
              text: finding.isAllergy
                  ? l10n.sourcePatientRecord
                  : finding.fromDdinter
                  ? l10n.sourceDdinter(version)
                  : l10n.sourceCatalog(version),
            ),
          ],
        ),
      ),
    );
  }
}

class _GapCard extends StatelessWidget {
  const _GapCard({super.key, required this.gap});
  final CoverageGap gap;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final existing = gap.existing;
    final reason = switch (gap.reason) {
      GapReason.notCovered => l10n.gapNotCovered(
        ingredientList([?gap.proposedIngredient, ?gap.existingIngredient]),
      ),
      GapReason.ingredientNotInSource => l10n.gapNotInSource(
        ltrPart(gap.missing.join(', ')),
      ),
      GapReason.unmappedMedication =>
        existing == null ? l10n.gapUnmappedProposed : l10n.gapUnmappedExisting,
      GapReason.unlinkedSharedReminder => l10n.gapUnlinkedReminder,
      GapReason.allergyNotMatched => l10n.gapAllergyNotMatched,
      GapReason.allergyNotChecked => l10n.gapAllergyNotChecked,
      GapReason.allergiesNotShared => l10n.gapAllergiesNotShared,
      GapReason.other => null,
    };
    return Card(
      margin: const EdgeInsets.only(bottom: AppSpace.cardGap),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            IconLine(
              icon: Icons.rule,
              color: AppColors.warning,
              bold: true,
              text: l10n.gapHeadline,
            ),
            if (existing != null)
              _MedicineLine(
                medicine: existing,
                text: l10n.existingMedicine(isolatedPart(existing.name)),
              ),
            if (gap.allergen case final allergen?)
              IconLine(
                icon: Icons.no_food_outlined,
                text: l10n.recordedAllergy(isolatedPart(allergen)),
              ),
            if (reason != null)
              IconLine(icon: Icons.info_outline, text: reason),
          ],
        ),
      ),
    );
  }
}

/// "AI warning, unverified" (ADR-027). It looks different from a finding on
/// purpose, and shows only fixed text from the app with the two ingredient
/// names.
class _AiWarningCard extends StatelessWidget {
  const _AiWarningCard({super.key, required this.warning});
  final AiWarning warning;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Container(
      margin: const EdgeInsets.only(bottom: AppSpace.cardGap),
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: AppColors.soft,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: AppColors.primary),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          IconLine(
            icon: Icons.auto_awesome_outlined,
            bold: true,
            text: l10n.aiWarningLabel,
          ),
          const SizedBox(height: 4),
          Text(
            l10n.aiWarningText(
              ltrPart(warning.proposedIngredient),
              ltrPart(warning.existingIngredient),
            ),
          ),
        ],
      ),
    );
  }
}
