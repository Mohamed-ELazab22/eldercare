import 'dart:async';

import 'package:flutter/services.dart' show LengthLimitingTextInputFormatter;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/text/bidi.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../medications/medication_widgets.dart' show IconLine, SectionError;
import 'ingredient_confirm_screen.dart';
import 'safety_models.dart';
import 'safety_repository.dart';
import 'safety_widgets.dart';

/// How long typing must pause before a request is sent.
const searchDelay = Duration(milliseconds: 400);

/// The AI is asked later than the search: it is slower, costs money and is
/// limited to 20 questions per minute.
const suggestDelay = Duration(milliseconds: 1200);

/// Asks before a medicine is kept as free text: its ingredients are not known
/// and interactions cannot be checked. True when the doctor continues.
Future<bool> confirmFreeText(BuildContext context, String name) async {
  final confirmed = await showDialog<bool>(
    context: context,
    builder: (context) {
      final l10n = AppLocalizations.of(context);
      return AlertDialog(
        icon: const Icon(
          Icons.warning_amber_outlined,
          color: AppColors.warning,
        ),
        title: Text(l10n.freeTextWarningTitle),
        content: SingleChildScrollView(
          child: Text(l10n.freeTextWarningText(isolatedPart(name))),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context).pop(false),
            child: Text(l10n.cancel),
          ),
          TextButton(
            key: const Key('confirm-free-text'),
            onPressed: () => Navigator.of(context).pop(true),
            child: Text(l10n.continueAsFreeText),
          ),
        ],
      );
    },
  );
  return confirmed == true;
}

/// Finds a medicine in the catalog (FR-038). Pops a [MedicineChoice], or null
/// when the user goes back.
///
/// A confident match is pre-selected, but nothing is chosen until the user
/// taps "Confirm this medicine". AI suggestions (doctors only, FR-045) are in
/// their own labelled section and are never pre-selected.
///
/// A doctor adding a medication may say it is not in the list: the next
/// screen confirms its active ingredients from the ingredient list, or keeps
/// it as free text (ADR-036).
class MedicineSearchScreen extends ConsumerStatefulWidget {
  const MedicineSearchScreen({
    super.key,
    this.initialQuery = '',
    this.allowFreeText = false,
    this.offerAiSuggestions = false,
  });

  final String initialQuery;

  /// A doctor may save a medication that is not in the list as free text.
  final bool allowFreeText;

  /// Doctors only; the server refuses patients.
  final bool offerAiSuggestions;

  @override
  ConsumerState<MedicineSearchScreen> createState() =>
      _MedicineSearchScreenState();
}

class _MedicineSearchScreenState extends ConsumerState<MedicineSearchScreen> {
  late final _text = TextEditingController(text: widget.initialQuery);
  Timer? _searchTimer;
  Timer? _suggestTimer;

  /// Grows with every change of the text, so a slow answer to an older text
  /// is ignored.
  int _turn = 0;

  bool _loading = false;
  Object? _error;
  List<CatalogMatch>? _matches;
  List<CatalogItem> _suggestions = const [];
  CatalogItem? _selected;

  /// The server said it has no AI provider: do not ask again.
  bool _aiUnavailable = false;

  String get _name => _text.text.trim();

  /// What is searched for: the server takes at most 100 characters, while a
  /// free-text name may have 200.
  String get _query => _name.length > SafetyRepository.maxQueryLength
      ? _name.substring(0, SafetyRepository.maxQueryLength).trim()
      : _name;

  bool get _longEnough => _query.length >= SafetyRepository.minQueryLength;

  @override
  void initState() {
    super.initState();
    if (_longEnough) {
      _loading = true;
      _search(_turn);
    }
  }

  @override
  void dispose() {
    _searchTimer?.cancel();
    _suggestTimer?.cancel();
    _text.dispose();
    super.dispose();
  }

  void _onChanged(String _) {
    _searchTimer?.cancel();
    _suggestTimer?.cancel();
    final turn = ++_turn;
    setState(() {
      // Old results do not belong to the new text, so they cannot be
      // confirmed by mistake.
      _matches = null;
      _suggestions = const [];
      _selected = null;
      _error = null;
      _loading = _longEnough;
    });
    if (_longEnough) _searchTimer = Timer(searchDelay, () => _search(turn));
  }

  Future<void> _search(int turn) async {
    try {
      final matches = await ref.read(safetyRepositoryProvider).search(_query);
      if (!mounted || turn != _turn) return;
      final confident = matches.isNotEmpty && matches.first.confident;
      setState(() {
        _loading = false;
        _matches = matches;
        _selected = confident ? matches.first.item : null;
      });
      if (!confident && widget.offerAiSuggestions && !_aiUnavailable) {
        _suggestTimer = Timer(suggestDelay, () => _suggest(turn));
      }
    } catch (e) {
      if (!mounted || turn != _turn) return;
      setState(() {
        _loading = false;
        _error = e;
      });
    }
  }

  /// Suggestions are only an extra: if they fail, nothing is shown.
  Future<void> _suggest(int turn) async {
    try {
      final result = await ref.read(safetyRepositoryProvider).suggest(_query);
      if (!result.available) _aiUnavailable = true;
      if (!mounted || turn != _turn) return;
      setState(() => _suggestions = result.items);
    } catch (_) {
      // The search results stay as they are.
    }
  }

  void _retry() {
    setState(() {
      _error = null;
      _loading = true;
    });
    _search(_turn);
  }

  /// Not in the list: confirm the active ingredients, or keep free text.
  Future<void> _notInList() async {
    final choice = await Navigator.of(context).push<MedicineChoice>(
      MaterialPageRoute(
        builder: (_) => IngredientConfirmScreen(
          name: _name,
          offerAiSuggestion: widget.offerAiSuggestions,
        ),
      ),
    );
    if (choice != null && mounted) {
      Navigator.of(context).pop<MedicineChoice>(choice);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final matches = _matches;
    final selected = _selected;
    return Scaffold(
      appBar: AppBar(title: AppBarTitle(l10n.chooseMedicineTitle)),
      body: SafeArea(
        child: Column(
          children: [
            Expanded(
              child: ListView(
                padding: AppSpace.screen,
                children: [
                  TextField(
                    key: const Key('medicine-search'),
                    controller: _text,
                    autofocus: widget.initialQuery.isEmpty,
                    autocorrect: false,
                    enableSuggestions: false,
                    textInputAction: TextInputAction.search,
                    // The longest name the server accepts.
                    inputFormatters: [LengthLimitingTextInputFormatter(200)],
                    decoration: InputDecoration(
                      labelText: l10n.searchMedicineLabel,
                      prefixIcon: const Icon(Icons.search),
                    ),
                    onChanged: _onChanged,
                  ),
                  if (!_longEnough)
                    IconLine(
                      icon: Icons.info_outline,
                      text: l10n.searchMedicineHint,
                    ),
                  const SizedBox(height: 16),
                  if (_loading)
                    const Padding(
                      padding: EdgeInsets.all(24),
                      child: Center(child: CircularProgressIndicator()),
                    ),
                  if (_error != null)
                    SectionError(
                      key: const Key('search-error'),
                      message: errorMessage(l10n, _error!),
                      onRetry: _retry,
                    ),
                  if (matches != null && matches.isEmpty)
                    EmptyState(
                      icon: Icons.search_off,
                      message: l10n.noMedicineFound,
                    ),
                  for (final match in matches ?? const <CatalogMatch>[])
                    _ProductOption(
                      key: Key('product-${match.item.id}'),
                      item: match.item,
                      note: match.confident ? l10n.closestMatch : null,
                      selected: selected?.id == match.item.id,
                      onTap: () => setState(() => _selected = match.item),
                    ),
                  if (_suggestions.isNotEmpty) ...[
                    const SizedBox(height: 8),
                    _AiSuggestions(
                      items: _suggestions,
                      selectedId: selected?.id,
                      onSelected: (item) => setState(() => _selected = item),
                    ),
                  ],
                  if (widget.allowFreeText && _longEnough) ...[
                    const SizedBox(height: 16),
                    OutlinedButton.icon(
                      key: const Key('use-free-text'),
                      onPressed: _notInList,
                      icon: const Icon(Icons.playlist_add_check),
                      label: Text(l10n.notInListButton),
                    ),
                  ],
                ],
              ),
            ),
            Padding(
              padding: const EdgeInsets.all(16),
              child: SubmitButton(
                key: const Key('confirm-medicine'),
                label: l10n.confirmMedicine,
                height: 56,
                onPressed: selected == null
                    ? null
                    : () =>
                          Navigator.of(context)
                              .pop<MedicineChoice>(CatalogChoice(selected)),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// One product to choose, marked with a radio icon and a border (never
/// colour alone).
class _ProductOption extends StatelessWidget {
  const _ProductOption({
    super.key,
    required this.item,
    required this.selected,
    required this.onTap,
    this.note,
  });

  final CatalogItem item;
  final bool selected;
  final VoidCallback onTap;
  final String? note;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      selected: selected,
      child: Card(
        margin: const EdgeInsets.only(bottom: AppSpace.cardGap),
        clipBehavior: Clip.antiAlias,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(12),
          side: selected
              ? const BorderSide(color: AppColors.primary, width: 2)
              : BorderSide.none,
        ),
        child: InkWell(
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(
                  selected
                      ? Icons.radio_button_checked
                      : Icons.radio_button_unchecked,
                  color: AppColors.primary,
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      ProductSummary(item: item),
                      if (note != null)
                        IconLine(
                          icon: Icons.info_outline,
                          text: note!,
                          bold: true,
                        ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// The AI's choices, in their own framed section with its own label.
class _AiSuggestions extends StatelessWidget {
  const _AiSuggestions({
    required this.items,
    required this.selectedId,
    required this.onSelected,
  });

  final List<CatalogItem> items;
  final String? selectedId;
  final ValueChanged<CatalogItem> onSelected;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Container(
      key: const Key('ai-suggestions'),
      padding: const EdgeInsets.fromLTRB(12, 12, 12, 0),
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
          Text(l10n.aiSuggestionHint),
          const SizedBox(height: 12),
          for (final item in items)
            _ProductOption(
              key: Key('ai-product-${item.id}'),
              item: item,
              selected: selectedId == item.id,
              onTap: () => onSelected(item),
            ),
        ],
      ),
    );
  }
}
