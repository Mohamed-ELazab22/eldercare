import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/auth/session.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/widgets/brand.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import 'auth_controller.dart';
import 'auth_heading.dart';
import 'password_field.dart';
import 'validators.dart';

/// Sign in (M16 layout). [role] is the account type chosen on the first
/// screen; it only changes the wording and the "create one" link. The
/// server's role decides which home opens.
class LoginScreen extends ConsumerStatefulWidget {
  const LoginScreen({super.key, this.role});

  final UserRole? role;

  @override
  ConsumerState<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends ConsumerState<LoginScreen> {
  final _form = GlobalKey<FormState>();
  final _email = TextEditingController();
  final _password = TextEditingController();
  bool _submitting = false;
  String? _error;

  @override
  void dispose() {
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
      // On success the router moves to the role's home screen by itself.
      await ref
          .read(authControllerProvider.notifier)
          .login(_email.text.trim(), _password.text);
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
      appBar: AppBar(actions: const [LanguageSwitchButton()]),
      body: SafeArea(
        child: SingleChildScrollView(
          padding: AppSpace.screen,
          child: Form(
            key: _form,
            child: AutofillGroup(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const Align(
                    alignment: AlignmentDirectional.centerStart,
                    child: BrandHeader(size: 44),
                  ),
                  const SizedBox(height: 24),
                  AuthHeading(title: l10n.loginTitle, role: widget.role),
                  const SizedBox(height: 24),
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
                    autofillHints: const [AutofillHints.password],
                    validator: (v) => validateRequired(l10n, v),
                    onSubmitted: (_) => _submit(),
                  ),
                  const SizedBox(height: 16),
                  if (_error != null) ...[
                    ErrorMessage(_error!),
                    const SizedBox(height: 16),
                  ],
                  SubmitButton(
                    key: const Key('login-button'),
                    label: l10n.loginButton,
                    busy: _submitting,
                    onPressed: _submit,
                    height: 56,
                  ),
                  const SizedBox(height: 16),
                  TextButton(
                    key: const Key('to-register'),
                    onPressed: () => context.go(
                      widget.role == null
                          ? '/register'
                          : '/register?role=${widget.role!.apiName}',
                    ),
                    child: Text(l10n.noAccount, textAlign: TextAlign.center),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
