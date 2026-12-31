import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/text/bidi.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../medications/medication_widgets.dart' show IconLine, SectionError;
import 'medicine_search_screen.dart' show confirmFreeText, searchDelay;
import 'safety_models.dart';
import 'safety_repository.dart';
import 'safety_widgets.dart';

/// The server accepts at most 10 confirmed ingredients.
const maxConfirmedIngredients = 10;

/// A medicine that is not in the catalog (ADR-036). Pops a [MedicineChoice],
/// or null when the doctor goes back.
///
/// Three choices:
/// - confirm the AI suggestion (ingredients from the list only, labelled
///   "AI suggestion");
/// - change it: choose the ingredients from the ingredient list;
/// - keep the medicine as free text (no check against the data).
///
/// Nothing is checked until the doctor confirms: the check then runs with
/// exactly the confirmed ingredients.
class IngredientConfirmScreen extends ConsumerStatefulWidget {
  const IngredientConfirmScreen({
    super.key,
    required this.name,
    this.offerAiSuggestion = true,
  });

  /// The name as the doctor typed it.
  final String name;

  /// Doctors only; the server refuses patients.
  final bool offerAiSuggestion;

  @override
  ConsumerState<IngredientConfirmScreen> createState() =>
      _IngredientConfirmScreenState();
}

class _IngredientConfirmScreenState
    extends ConsumerState<IngredientConfirmScreen> {
  final _search = TextEditingController();
  Timer? _searchTimer;
  int _turn = 0;

  bool _asking = false;
  List<IngredientItem> _suggested = const [];

  /// True once the doctor chose to change (or there is nothing to confirm).
  bool _editing = false;
  final List<IngredientItem> _chosen = [];

  bool _searching = false;
  Object? _searchError;
  List<IngredientItem>? _results;

  String get _query => _search.text.trim();

  @override
  void initState() {
    super.initState();
    if (widget.offerAiSuggestion) {
      _asking = true;
      _askAi();
    }
  }

  @override
  void dispose() {
    _searchTimer?.cancel();
    _search.dispose();
    super.dispose();
  }

  /// The AI is only an extra: if it fails, there is simply no suggestion.
  Future<void> _askAi() async {
    final name = widget.name.length > SafetyRepository.maxQueryLength
        ? widget.name.substring(0, SafetyRepository.maxQueryLength).trim()
        : widget.name;
    List<IngredientItem> items = const [];
    try {
      items =
          (await ref.read(safetyRepositoryProvider).suggestIngredients(name))
              .items;
    } catch (_) {
      // No suggestion: the doctor can still choose from the list.
    }
    if (!mounted) return;
    setState(() {
      _asking = false;
      _suggested = items.take(maxConfirmedIngredients).toList();
    });
  }

  void _startEditing() {
    setState(() {
      _editing = true;
      if (_chosen.isEmpty) _chosen.addAll(_suggested);
    });
  }

  void _onSearchChanged(String _) {
    _searchTimer?.cancel();
    final turn = ++_turn;
    final longEnough = _query.length >= SafetyRepository.minQueryLength;
    setState(() {
      _results = null;
      _searchError = null;
      _searching = longEnough;
    });
    if (longEnough) _searchTimer = Timer(searchDelay, () => _find(turn));
  }

  Future<void> _find(int turn) async {
    try {
      final items = await ref
          .read(safetyRepositoryProvider)
          .searchIngredients(_query);
      if (!mounted || turn != _turn) return;
      setState(() {
        _searching = false;
        _results = items;
      });
    } catch (e) {
      if (!mounted || turn != _turn) return;
      setState(() {
        _searching = false;
        _searchError = e;
      });
    }
  }

  void _add(IngredientItem item) {
    if (_chosen.contains(item) || _chosen.length >= maxConfirmedIngredients) {
      return;
    }
    setState(() => _chosen.add(item));
  }

  void _confirm(List<IngredientItem> ingredients) {
    // "AI suggestion" only when the doctor kept the suggestion as it was.
    final fromAi =
        _suggested.isNotEmpty &&
        ingredients.length == _suggested.length &&
        ingredients.toSet().containsAll(_suggested);
    Navigator.of(context).pop<MedicineChoice>(
      ConfirmedIngredientsChoice(
        name: widget.name,
        ingredients: List.unmodifiable(ingredients),
        fromAi: fromAi,
      ),
    );
  }

  Future<void> _keepFreeText() async {
    if (await confirmFreeText(context, widget.name) && mounted) {
      Navigator.of(context).pop<MedicineChoice>(FreeTextChoice(widget.name));
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final editing = _editing || (!_asking && _suggested.isEmpty);
    return Scaffold(
      appBar: AppBar(title: AppBarTitle(l10n.notInCatalogTitle)),
      body: SafeArea(
        child: ListView(
          padding: AppSpace.screen,
          children: [
            Text(
              l10n.notInCatalogIntro(isolatedPart(widget.name)),
              style: Theme.of(context).textTheme.bodyLarge,
            ),
            const SizedBox(height: 16),
            if (widget.offerAiSuggestion) _aiSection(l10n),
            if (editing) ...[
              const SizedBox(height: 16),
              ..._editor(l10n),
            ] else if (!_asking) ...[
              const SizedBox(height: 12),
              OutlinedButton.icon(
                key: const Key('change-ingredients'),
                onPressed: _startEditing,
                icon: const Icon(Icons.edit_outlined),
                label: Text(l10n.changeIngredients),
              ),
            ],
            const SizedBox(height: 12),
            OutlinedButton.icon(
              key: const Key('keep-free-text'),
              onPressed: _keepFreeText,
              icon: const Icon(Icons.edit_note),
              label: Text(l10n.keepAsFreeText),
            ),
          ],
        ),
      ),
    );
  }

  /// The AI's suggestion, in its own framed section with its own label.
  Widget _aiSection(AppLocalizations l10n) {
    return Container(
      key: const Key('ai-ingredients'),
      padding: AppSpace.card,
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
            text: l10n.aiSuggestionTitle,
            bold: true,
          ),
          if (_asking)
            Row(
              children: [
                const SizedBox(
                  width: 20,
                  height: 20,
                  child: CircularProgressIndicator(strokeWidth: 2),
                ),
                const SizedBox(width: 12),
                Expanded(child: Text(l10n.aiIngredientsAsking)),
              ],
            )
          else if (_suggested.isEmpty)
            Text(l10n.aiIngredientsNone, key: const Key('ai-ingredients-none'))
          else ...[
            Text(
              l10n.aiIngredientsQuestion(
                ingredientList([for (final i in _suggested) i.name]),
              ),
              key: const Key('ai-ingredients-question'),
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const SizedBox(height: 4),
            Text(l10n.aiIngredientsHint),
            if (!_editing) ...[
              const SizedBox(height: 12),
              SubmitButton(
                key: const Key('confirm-ingredients'),
                label: l10n.confirmIngredients,
                height: 56,
                onPressed: () => _confirm(_suggested),
              ),
            ],
          ],
        ],
      ),
    );
  }

  List<Widget> _editor(AppLocalizations l10n) {
    final results = _results;
    return [
      TextField(
        key: const Key('ingredient-search'),
        controller: _search,
        autocorrect: false,
        enableSuggestions: false,
        textInputAction: TextInputAction.search,
        decoration: InputDecoration(
          labelText: l10n.ingredientSearchLabel,
          prefixIcon: const Icon(Icons.search),
        ),
        onChanged: _onSearchChanged,
      ),
      IconLine(icon: Icons.info_outline, text: l10n.ingredientListOnly),
      if (_searching)
        const Padding(
          padding: EdgeInsets.all(16),
          child: Center(child: CircularProgressIndicator()),
        ),
      if (_searchError != null)
        SectionError(
          message: errorMessage(l10n, _searchError!),
          onRetry: () => _onSearchChanged(_query),
        ),
      if (results != null && results.isEmpty)
        EmptyState(icon: Icons.search_off, message: l10n.noIngredientFound),
      for (final item in results ?? const <IngredientItem>[])
        ListTile(
          key: Key('ingredient-${item.id}'),
          leading: Icon(
            _chosen.contains(item)
                ? Icons.check_box
                : Icons.check_box_outline_blank,
            color: AppColors.primary,
          ),
          title: Text(ltrPart(item.name)),
          onTap: () => _add(item),
        ),
      const SizedBox(height: 12),
      Semantics(
        header: true,
        child: Text(
          l10n.chosenIngredientsTitle,
          style: Theme.of(context).textTheme.titleMedium,
        ),
      ),
      const SizedBox(height: 8),
      Wrap(
        spacing: 8,
        runSpacing: 8,
        children: [
          for (final item in _chosen)
            InputChip(
              key: Key('chosen-${item.id}'),
              label: Text(ltrPart(item.name)),
              deleteButtonTooltipMessage: l10n.removeIngredient(item.name),
              onDeleted: () => setState(() => _chosen.remove(item)),
            ),
        ],
      ),
      const SizedBox(height: 12),
      SubmitButton(
        key: const Key('use-chosen-ingredients'),
        label: l10n.useChosenIngredients,
        height: 56,
        onPressed: _chosen.isEmpty ? null : () => _confirm(_chosen),
      ),
    ];
  }
}
