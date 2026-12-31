import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../profile/profile_models.dart';
import '../profile/profile_widgets.dart';
import 'directory_repository.dart';

/// FR-010: doctors search physiotherapists by name and specialty.
/// (Choosing one for a referral comes with referrals in M6.)
class DirectoryScreen extends ConsumerStatefulWidget {
  const DirectoryScreen({super.key});

  @override
  ConsumerState<DirectoryScreen> createState() => _DirectoryScreenState();
}

class _DirectoryScreenState extends ConsumerState<DirectoryScreen> {
  final _query = TextEditingController();
  String? _specialty;

  final _items = <PhysiotherapistEntry>[];
  int _total = 0;
  bool _loading = false;
  Object? _error;

  /// Numbers each search, so an older answer that arrives late is ignored.
  int _request = 0;

  @override
  void initState() {
    super.initState();
    _load(reset: true);
  }

  @override
  void dispose() {
    _query.dispose();
    super.dispose();
  }

  /// [reset]: a new search from the first page; otherwise the next page.
  Future<void> _load({required bool reset}) async {
    final request = ++_request;
    setState(() {
      _loading = true;
      _error = null;
      if (reset) {
        _items.clear();
        _total = 0;
      }
    });
    try {
      final page = await ref
          .read(directoryRepositoryProvider)
          .search(
            query: _query.text.trim(),
            specialty: _specialty,
            offset: _items.length,
          );
      if (!mounted || request != _request) return;
      setState(() {
        _items.addAll(page.items);
        _total = page.total;
      });
    } catch (e) {
      if (mounted && request == _request) setState(() => _error = e);
    } finally {
      if (mounted && request == _request) setState(() => _loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Scaffold(
      appBar: AppBar(title: AppBarTitle(l10n.directoryTitle)),
      body: SafeArea(
        child: ListView(
          padding: AppSpace.screen,
          children: [
            TextField(
              key: const Key('directory-search'),
              controller: _query,
              maxLength: 100,
              textInputAction: TextInputAction.search,
              onSubmitted: (_) => _load(reset: true),
              decoration: InputDecoration(
                labelText: l10n.searchByName,
                counterText: '',
                suffixIcon: IconButton(
                  key: const Key('directory-search-button'),
                  tooltip: l10n.search,
                  icon: const Icon(Icons.search),
                  onPressed: () => _load(reset: true),
                ),
              ),
            ),
            const SizedBox(height: 12),
            DropdownButtonFormField<String?>(
              key: const Key('directory-specialty'),
              initialValue: _specialty,
              isExpanded: true,
              decoration: InputDecoration(labelText: l10n.fieldSpecialty),
              items: [
                DropdownMenuItem(value: null, child: Text(l10n.allSpecialties)),
                for (final code in physiotherapistSpecialties)
                  DropdownMenuItem(
                    value: code,
                    child: Text(specialtyLabel(l10n, code)),
                  ),
              ],
              onChanged: (v) {
                _specialty = v;
                _load(reset: true);
              },
            ),
            const SizedBox(height: 16),
            ..._results(l10n),
          ],
        ),
      ),
    );
  }

  List<Widget> _results(AppLocalizations l10n) {
    if (_error != null && _items.isEmpty) {
      return [
        ErrorView(
          message: errorMessage(l10n, _error!),
          onRetry: () => _load(reset: true),
        ),
      ];
    }
    if (_loading && _items.isEmpty) return const [LoadingView()];
    if (_items.isEmpty) {
      return [EmptyState(icon: Icons.search_off, message: l10n.directoryEmpty)];
    }
    return [
      Text(
        l10n.directoryCount(_total),
        key: const Key('directory-count'),
        style: Theme.of(context).textTheme.bodySmall,
      ),
      const SizedBox(height: 8),
      for (final entry in _items) _EntryCard(entry),
      if (_error != null) ...[
        const SizedBox(height: 8),
        ErrorMessage(errorMessage(l10n, _error!)),
      ],
      if (_items.length < _total) ...[
        const SizedBox(height: 8),
        OutlinedButton(
          key: const Key('directory-more'),
          onPressed: _loading ? null : () => _load(reset: false),
          child: _loading
              ? const SizedBox.square(
                  dimension: 24,
                  child: CircularProgressIndicator(strokeWidth: 3),
                )
              : Text(l10n.loadMore),
        ),
      ],
    ];
  }
}

class _EntryCard extends StatelessWidget {
  const _EntryCard(this.entry);
  final PhysiotherapistEntry entry;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              entry.fullName,
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const SizedBox(height: 4),
            Text(specialtyLabel(l10n, entry.specialty)),
            Text(entry.demoInstitution),
            if (entry.isDemoAccount) ...[
              const SizedBox(height: 8),
              const DemoBadge(),
            ],
          ],
        ),
      ),
    );
  }
}
