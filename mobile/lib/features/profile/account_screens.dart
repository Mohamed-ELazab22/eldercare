import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../auth/auth_controller.dart';
import '../auth/password_field.dart';
import '../auth/validators.dart';

/// FR-003: change the password. The server signs out every other device.
class ChangePasswordScreen extends ConsumerStatefulWidget {
  const ChangePasswordScreen({super.key});

  @override
  ConsumerState<ChangePasswordScreen> createState() =>
      _ChangePasswordScreenState();
}

class _ChangePasswordScreenState extends ConsumerState<ChangePasswordScreen> {
  final _form = GlobalKey<FormState>();
  final _current = TextEditingController();
  final _new = TextEditingController();
  final _repeat = TextEditingController();
  bool _saving = false;
  String? _error;

  @override
  void dispose() {
    _current.dispose();
    _new.dispose();
    _repeat.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!_form.currentState!.validate()) return;
    final l10n = AppLocalizations.of(context);
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      await ref
          .read(authControllerProvider.notifier)
          .changePassword(_current.text, _new.text);
      if (!mounted) return;
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(l10n.passwordChanged)));
      context.pop();
    } catch (e) {
      if (mounted) setState(() => _error = errorMessage(l10n, e));
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Scaffold(
      appBar: AppBar(title: AppBarTitle(l10n.changePassword)),
      body: SafeArea(
        child: Form(
          key: _form,
          child: ListView(
            padding: AppSpace.screen,
            children: [
              PasswordField(
                key: const Key('current-password'),
                controller: _current,
                label: l10n.currentPasswordLabel,
                autofillHints: const [AutofillHints.password],
                validator: (v) => validateRequired(l10n, v),
              ),
              const SizedBox(height: 16),
              PasswordField(
                key: const Key('new-password'),
                controller: _new,
                label: l10n.newPasswordLabel,
                helperText: l10n.passwordHelp,
                autofillHints: const [AutofillHints.newPassword],
                validator: (v) => validateNewPassword(l10n, v),
              ),
              const SizedBox(height: 16),
              PasswordField(
                key: const Key('repeat-password'),
                controller: _repeat,
                label: l10n.confirmPasswordLabel,
                validator: (v) =>
                    v == _new.text ? null : l10n.validationPasswordsDiffer,
              ),
              const SizedBox(height: 16),
              if (_error != null) ...[
                ErrorMessage(_error!),
                const SizedBox(height: 16),
              ],
              SubmitButton(
                key: const Key('save-password'),
                label: l10n.changePassword,
                busy: _saving,
                onPressed: _submit,
                height: 56,
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// FR-009: deactivate the account after the password and a confirmation.
class DeactivateAccountScreen extends ConsumerStatefulWidget {
  const DeactivateAccountScreen({super.key});

  @override
  ConsumerState<DeactivateAccountScreen> createState() =>
      _DeactivateAccountScreenState();
}

class _DeactivateAccountScreenState
    extends ConsumerState<DeactivateAccountScreen> {
  final _form = GlobalKey<FormState>();
  final _password = TextEditingController();
  bool _working = false;
  String? _error;

  @override
  void dispose() {
    _password.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!_form.currentState!.validate()) return;
    final l10n = AppLocalizations.of(context);
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(l10n.deactivateConfirmTitle),
        content: Text(l10n.deactivateConfirmBody),
        actions: [
          TextButton(
            key: const Key('deactivate-cancel'),
            onPressed: () => Navigator.of(context).pop(false),
            child: Text(l10n.cancel),
          ),
          TextButton(
            key: const Key('deactivate-confirm'),
            style: TextButton.styleFrom(foregroundColor: AppColors.alert),
            onPressed: () => Navigator.of(context).pop(true),
            child: Text(l10n.deactivateButton),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;

    setState(() {
      _working = true;
      _error = null;
    });
    try {
      // On success the user is signed out and the router opens the login screen.
      await ref
          .read(authControllerProvider.notifier)
          .deactivate(_password.text);
    } catch (e) {
      if (mounted) setState(() => _error = errorMessage(l10n, e));
    } finally {
      if (mounted) setState(() => _working = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Scaffold(
      appBar: AppBar(title: AppBarTitle(l10n.deactivateAccount)),
      body: SafeArea(
        child: Form(
          key: _form,
          child: ListView(
            padding: AppSpace.screen,
            children: [
              Text(
                l10n.deactivateExplanation,
                style: Theme.of(context).textTheme.bodyLarge,
              ),
              const SizedBox(height: 24),
              Text(l10n.deactivatePasswordPrompt),
              const SizedBox(height: 8),
              PasswordField(
                key: const Key('deactivate-password'),
                controller: _password,
                label: l10n.passwordLabel,
                autofillHints: const [AutofillHints.password],
                validator: (v) => validateRequired(l10n, v),
              ),
              const SizedBox(height: 16),
              if (_error != null) ...[
                ErrorMessage(_error!),
                const SizedBox(height: 16),
              ],
              ConstrainedBox(
                constraints: const BoxConstraints(minHeight: 56),
                child: FilledButton.icon(
                  key: const Key('deactivate-submit'),
                  style: FilledButton.styleFrom(
                    backgroundColor: AppColors.alert,
                  ),
                  onPressed: _working ? null : _submit,
                  icon: _working
                      ? const SizedBox.square(
                          dimension: 24,
                          child: CircularProgressIndicator(strokeWidth: 3),
                        )
                      : const Icon(Icons.person_off_outlined),
                  label: Text(l10n.deactivateAccount),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
