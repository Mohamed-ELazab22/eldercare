import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/auth/session.dart';
import '../../core/text/bidi.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../auth/register_screen.dart' show roleName;
import '../profile/profile_models.dart' show specialtyLabel;
import '../profile/profile_widgets.dart';
import 'care_models.dart';
import 'care_repository.dart';
import 'care_widgets.dart';

/// Enter someone's code, see who sent it (FR-012), then accept or reject.
///
/// A patient accepting a doctor's code chooses the scopes on this screen
/// (none is allowed). A doctor sees only the patient's name and the scopes the
/// patient attached. The screen closes after accepting or rejecting.
class EnterCodeScreen extends ConsumerStatefulWidget {
  const EnterCodeScreen({super.key, required this.role});
  final UserRole role;

  @override
  ConsumerState<EnterCodeScreen> createState() => _EnterCodeScreenState();
}

class _EnterCodeScreenState extends ConsumerState<EnterCodeScreen> {
  final _formKey = GlobalKey<FormState>();
  final _codeField = TextEditingController();
  final _scopes = <Scope>{};

  /// The code that was checked, normalized; null until a preview is shown.
  String? _code;
  InvitationPreview? _preview;
  bool _busy = false;
  Object? _error;

  bool get _isPatient => widget.role == UserRole.patient;

  @override
  void dispose() {
    _codeField.dispose();
    super.dispose();
  }

  /// Runs a server call with the busy flag and error handling.
  Future<void> _run(Future<void> Function() call) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await call();
    } catch (e) {
      if (mounted) setState(() => _error = e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _check() async {
    if (!_formKey.currentState!.validate()) return;
    final code = normalizeCode(_codeField.text)!;
    await _run(() async {
      final preview = await ref.read(careRepositoryProvider).preview(code);
      if (!mounted) return;
      setState(() {
        _code = code;
        _preview = preview;
        _scopes.clear();
      });
    });
  }

  Future<void> _accept() async {
    final l10n = AppLocalizations.of(context);
    final messenger = ScaffoldMessenger.of(context);
    final name = _preview!.inviterName;
    await _run(() async {
      await ref
          .read(careRepositoryProvider)
          .accept(_code!, scopes: _isPatient ? _scopes.toList() : null);
      ref.invalidate(myRelationshipsProvider);
      messenger.showSnackBar(
        SnackBar(content: Text(l10n.connectedWith(isolatedPart(name)))),
      );
      if (mounted) Navigator.of(context).pop();
    });
  }

  Future<void> _reject() async {
    final l10n = AppLocalizations.of(context);
    final messenger = ScaffoldMessenger.of(context);
    final confirmed = await confirmAction(
      context,
      message: l10n.rejectInvitationConfirm,
      confirmLabel: l10n.reject,
      confirmKey: 'confirm-reject',
    );
    if (!confirmed || !mounted) return;
    await _run(() async {
      await ref.read(careRepositoryProvider).reject(_code!);
      messenger.showSnackBar(SnackBar(content: Text(l10n.invitationRejected)));
      if (mounted) Navigator.of(context).pop();
    });
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final buttonHeight = _isPatient ? 56.0 : 48.0;
    return Scaffold(
      appBar: AppBar(title: AppBarTitle(l10n.enterCode)),
      body: SafeArea(
        child: ListView(
          padding: AppSpace.screen,
          children: [
            Form(
              key: _formKey,
              child: TextFormField(
                key: const Key('code-field'),
                controller: _codeField,
                // Codes are Latin letters and digits, even in Arabic mode.
                textDirection: TextDirection.ltr,
                textCapitalization: TextCapitalization.characters,
                autocorrect: false,
                enableSuggestions: false,
                maxLength: 12,
                textInputAction: TextInputAction.done,
                style: const TextStyle(fontSize: 22, letterSpacing: 2),
                decoration: InputDecoration(
                  labelText: l10n.codeLabel,
                  counterText: '',
                ),
                validator: (value) => normalizeCode(value ?? '') == null
                    ? l10n.codeInvalidFormat
                    : null,
                onChanged: (_) {
                  // A changed code needs a new check before accepting.
                  if (_preview != null) {
                    setState(() {
                      _preview = null;
                      _code = null;
                    });
                  }
                },
                onFieldSubmitted: (_) => _check(),
              ),
            ),
            const SizedBox(height: 12),
            if (_preview == null)
              SubmitButton(
                key: const Key('check-code'),
                label: l10n.checkCode,
                busy: _busy,
                onPressed: _check,
                height: buttonHeight,
              ),
            if (_error != null) ...[
              const SizedBox(height: 12),
              ErrorMessage(errorMessage(l10n, _error!)),
            ],
            if (_preview != null) ..._previewSection(l10n, buttonHeight),
          ],
        ),
      ),
    );
  }

  List<Widget> _previewSection(AppLocalizations l10n, double buttonHeight) {
    final preview = _preview!;
    final role = preview.fromDoctor ? UserRole.doctor : UserRole.patient;
    return [
      const SizedBox(height: 8),
      Card(
        key: const Key('invitation-preview'),
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(l10n.invitationFrom),
              const SizedBox(height: 4),
              Text(
                preview.inviterName,
                key: const Key('inviter-name'),
                style: Theme.of(context).textTheme.titleLarge,
              ),
              const SizedBox(height: 8),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  Chip(
                    avatar: const Icon(Icons.badge_outlined),
                    label: Text(roleName(l10n, role)),
                  ),
                  if (preview.isDemoAccount) const DemoBadge(),
                ],
              ),
              if (preview.specialty != null) ...[
                const SizedBox(height: 8),
                Text(specialtyLabel(l10n, preview.specialty!)),
              ],
            ],
          ),
        ),
      ),
      const SizedBox(height: 16),
      if (_isPatient) ...[
        Text(
          l10n.chooseScopesTitle,
          style: Theme.of(context).textTheme.titleMedium,
        ),
        ScopeSwitches(
          selected: _scopes,
          onChanged: _busy
              ? null
              : (scope, on) => setState(
                  () => on ? _scopes.add(scope) : _scopes.remove(scope),
                ),
        ),
        Text(l10n.noScopesHint),
      ] else ...[
        Text(
          preview.proposedScopes.isEmpty
              ? l10n.patientSharesNothing
              : l10n.patientWillShare,
          style: Theme.of(context).textTheme.titleMedium,
        ),
        if (preview.proposedScopes.isNotEmpty) ...[
          const SizedBox(height: 8),
          ScopeChips(preview.proposedScopes),
        ],
      ],
      const SizedBox(height: 16),
      SubmitButton(
        key: const Key('accept-invitation'),
        label: l10n.accept,
        busy: _busy,
        onPressed: _accept,
        height: buttonHeight,
      ),
      const SizedBox(height: 8),
      SizedBox(
        width: double.infinity,
        height: buttonHeight,
        child: OutlinedButton(
          key: const Key('reject-invitation'),
          onPressed: _busy ? null : _reject,
          child: Text(l10n.reject, style: const TextStyle(fontSize: 18)),
        ),
      ),
    ];
  }
}
