import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/auth/session.dart';
import '../../core/theme/app_colors.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import 'auth_controller.dart';
import 'password_field.dart';
import 'validators.dart';

/// FR-001: email, password, full name and one of the three roles.
class RegisterScreen extends ConsumerStatefulWidget {
  const RegisterScreen({super.key});

  @override
  ConsumerState<RegisterScreen> createState() => _RegisterScreenState();
}

class _RegisterScreenState extends ConsumerState<RegisterScreen> {
  final _form = GlobalKey<FormState>();
  final _fullName = TextEditingController();
  final _email = TextEditingController();
  final _password = TextEditingController();
  UserRole _role = UserRole.patient;
  bool _submitting = false;
  String? _error;

  @override
  void dispose() {
    _fullName.dispose();
    _email.dispose();
    _password.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!_form.currentState!.validate()) return;
    final l10n = AppLocalizations.of(context);
    setState(() {
      _submitting = true;
      _error = null;
    });
    try {
      await ref
          .read(authControllerProvider.notifier)
          .register(
            email: _email.text.trim(),
            password: _password.text,
            fullName: _fullName.text.trim(),
            role: _role,
          );
    } catch (e) {
      if (mounted) setState(() => _error = errorMessage(l10n, e));
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Scaffold(
      appBar: AppBar(
        title: Text(l10n.registerTitle),
        actions: const [LanguageSwitchButton()],
      ),
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(24),
          child: Form(
            key: _form,
            child: AutofillGroup(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  TextFormField(
                    key: const Key('full-name'),
                    controller: _fullName,
                    decoration: InputDecoration(labelText: l10n.fullNameLabel),
                    autofillHints: const [AutofillHints.name],
                    textInputAction: TextInputAction.next,
                    validator: (v) => validateFullName(l10n, v),
                  ),
                  const SizedBox(height: 16),
                  TextFormField(
                    key: const Key('email'),
                    controller: _email,
                    decoration: InputDecoration(labelText: l10n.emailLabel),
                    keyboardType: TextInputType.emailAddress,
                    // Email addresses are always left-to-right, also in Arabic.
                    textDirection: TextDirection.ltr,
                    autofillHints: const [AutofillHints.email],
                    textInputAction: TextInputAction.next,
                    validator: (v) => validateEmail(l10n, v),
                  ),
                  const SizedBox(height: 16),
                  PasswordField(
                    key: const Key('password'),
                    controller: _password,
                    label: l10n.passwordLabel,
                    helperText: l10n.passwordHelp,
                    autofillHints: const [AutofillHints.newPassword],
                    validator: (v) => validateNewPassword(l10n, v),
                  ),
                  const SizedBox(height: 24),
                  Text(
                    l10n.roleQuestion,
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                  const SizedBox(height: 8),
                  RadioGroup<UserRole>(
                    groupValue: _role,
                    onChanged: (role) => setState(() => _role = role!),
                    child: Column(
                      children: [
                        for (final role in UserRole.values)
                          RadioListTile<UserRole>(
                            key: Key('role-${role.apiName}'),
                            value: role,
                            title: Text(roleName(l10n, role)),
                            subtitle: Text(_roleHint(l10n, role)),
                          ),
                      ],
                    ),
                  ),
                  if (_role.isProvider)
                    Padding(
                      padding: const EdgeInsets.symmetric(vertical: 8),
                      child: Row(
                        children: [
                          const Icon(
                            Icons.info_outline,
                            color: AppColors.statusWarning,
                          ),
                          const SizedBox(width: 8),
                          Expanded(child: Text(l10n.demoAccountNote)),
                        ],
                      ),
                    ),
                  const SizedBox(height: 16),
                  if (_error != null) ...[
                    ErrorMessage(_error!),
                    const SizedBox(height: 16),
                  ],
                  SubmitButton(
                    key: const Key('register-button'),
                    label: l10n.registerButton,
                    busy: _submitting,
                    onPressed: _submit,
                    height: 56,
                  ),
                  const SizedBox(height: 8),
                  TextButton(
                    key: const Key('to-login'),
                    onPressed: () => context.go('/login'),
                    child: Text(l10n.haveAccount, textAlign: TextAlign.center),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  String _roleHint(AppLocalizations l10n, UserRole role) => switch (role) {
    UserRole.patient => l10n.patientRoleHint,
    UserRole.doctor => l10n.doctorRoleHint,
    UserRole.physiotherapist => l10n.physiotherapistRoleHint,
  };
}

/// The translated name of a role.
String roleName(AppLocalizations l10n, UserRole role) => switch (role) {
  UserRole.patient => l10n.rolePatient,
  UserRole.doctor => l10n.roleDoctor,
  UserRole.physiotherapist => l10n.rolePhysiotherapist,
};
