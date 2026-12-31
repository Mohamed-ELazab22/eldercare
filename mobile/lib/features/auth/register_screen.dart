import 'package:flutter/services.dart'
    show FilteringTextInputFormatter, LengthLimitingTextInputFormatter;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/auth/session.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/theme/app_theme.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import 'auth_controller.dart';
import 'auth_heading.dart';
import 'password_field.dart';
import 'validators.dart';

/// FR-001, with the M16 layout: email, password, full name, and the role
/// chosen on the first screen. A patient may add gender and date of birth; a
/// doctor or physiotherapist must give the syndicate registration number,
/// which the operator sees when approving the account (ADR-042).
/// The health-data consent box must be ticked (ADR-041). The patient form is
/// in Egyptian Arabic; the doctor and physiotherapist form is formal.
class RegisterScreen extends ConsumerStatefulWidget {
  const RegisterScreen({super.key, this.role = UserRole.patient});

  final UserRole role;

  @override
  ConsumerState<RegisterScreen> createState() => _RegisterScreenState();
}

class _RegisterScreenState extends ConsumerState<RegisterScreen> {
  final _form = GlobalKey<FormState>();
  final _fullName = TextEditingController();
  final _email = TextEditingController();
  final _password = TextEditingController();
  final _syndicateNumber = TextEditingController();
  String? _gender;
  DateTime? _birth;
  bool _consent = false;
  bool _triedSubmit = false;
  bool _submitting = false;
  String? _error;

  UserRole get _role => widget.role;

  /// Which wording of the consent lines to use (see the ARB description).
  String get _wording => switch (_role) {
    UserRole.patient => _gender == 'female' ? 'patientFemale' : 'patient',
    _ => 'formal',
  };

  @override
  void dispose() {
    _fullName.dispose();
    _email.dispose();
    _password.dispose();
    _syndicateNumber.dispose();
    super.dispose();
  }

  Future<void> _pickBirthDate() async {
    final now = DateTime.now();
    final picked = await showDatePicker(
      context: context,
      initialDate: _birth ?? DateTime(now.year - 70),
      firstDate: DateTime(1900),
      lastDate: now,
      initialEntryMode: DatePickerEntryMode.input,
    );
    if (picked != null) setState(() => _birth = picked);
  }

  Future<void> _submit() async {
    // Both checks run, so every missing answer is shown at once.
    final fieldsOk = _form.currentState!.validate();
    if (!fieldsOk || !_consent) return;
    final l10n = AppLocalizations.of(context);
    setState(() {
      _submitting = true;
      _error = null;
    });
    final patient = _role == UserRole.patient;
    try {
      await ref
          .read(authControllerProvider.notifier)
          .register(
            email: _email.text.trim(),
            password: _password.text,
            fullName: _fullName.text.trim(),
            role: _role,
            gender: patient ? _gender : null,
            dateOfBirth: patient ? _birth : null,
            syndicateNumber: patient ? null : _syndicateNumber.text.trim(),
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
    final locale = Localizations.localeOf(context).toLanguageTag();
    final titleStyle = Theme.of(context).textTheme.titleMedium;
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
                  AuthHeading(
                    title: l10n.registerTitle,
                    role: _role,
                    subtitle: l10n.signUpFor(_role.apiName),
                  ),
                  const SizedBox(height: 16),
                  if (_role.isProvider) ...[
                    _DemoNote(text: l10n.demoAccountNote),
                    const SizedBox(height: 16),
                  ],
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
                  if (_role.isProvider) ...[
                    const SizedBox(height: 16),
                    TextFormField(
                      key: const Key('syndicate-number'),
                      controller: _syndicateNumber,
                      decoration: InputDecoration(
                        labelText: l10n.syndicateNumberLabel,
                        helperText: l10n.syndicateNumberHelp,
                        helperMaxLines: 3,
                      ),
                      keyboardType: TextInputType.number,
                      // A number reads left to right, also in Arabic.
                      textDirection: TextDirection.ltr,
                      inputFormatters: [
                        FilteringTextInputFormatter.allow(
                          RegExp('[0-9٠-٩۰-۹]'),
                        ),
                        LengthLimitingTextInputFormatter(20),
                      ],
                      textInputAction: TextInputAction.next,
                      validator: (v) => validateSyndicateNumber(l10n, v),
                    ),
                  ],
                  if (_role == UserRole.patient) ...[
                    const SizedBox(height: 20),
                    Text(l10n.signUpBirthLabel, style: titleStyle),
                    const SizedBox(height: 8),
                    Row(
                      children: [
                        Expanded(
                          child: OutlinedButton.icon(
                            key: const Key('birth-date'),
                            onPressed: _pickBirthDate,
                            icon: const Icon(Icons.calendar_today_outlined),
                            label: Text(
                              _birth == null
                                  ? l10n.chooseDate
                                  : DateFormat.yMMMMd(locale).format(_birth!),
                            ),
                          ),
                        ),
                        if (_birth != null)
                          IconButton(
                            key: const Key('birth-date-clear'),
                            tooltip: l10n.clearValue,
                            onPressed: () => setState(() => _birth = null),
                            icon: const Icon(Icons.clear),
                          ),
                      ],
                    ),
                    const SizedBox(height: 20),
                    Text(l10n.signUpGenderLabel, style: titleStyle),
                    const SizedBox(height: 8),
                    _GenderTiles(
                      value: _gender,
                      // Tapping the chosen tile again clears it: gender is optional.
                      onChanged: (g) =>
                          setState(() => _gender = _gender == g ? null : g),
                    ),
                  ],
                  const SizedBox(height: 20),
                  PasswordField(
                    key: const Key('password'),
                    controller: _password,
                    label: l10n.passwordLabel,
                    helperText: l10n.passwordHelp,
                    autofillHints: const [AutofillHints.newPassword],
                    validator: (v) => validateNewPassword(l10n, v),
                  ),
                  const SizedBox(height: 20),
                  ConsentBox(
                    value: _consent,
                    text: l10n.consentCheckbox(_wording),
                    onChanged: (v) => setState(() => _consent = v),
                    error: !_consent && _triedSubmit
                        ? l10n.consentRequired(_wording)
                        : null,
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
                    onPressed: () {
                      setState(() => _triedSubmit = true);
                      _submit();
                    },
                    height: 56,
                  ),
                  const SizedBox(height: 8),
                  TextButton(
                    key: const Key('to-login'),
                    onPressed: () => context.go('/login?role=${_role.apiName}'),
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
}

class _DemoNote extends StatelessWidget {
  const _DemoNote({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) => Container(
    key: const Key('demo-note'),
    padding: AppSpace.card,
    decoration: BoxDecoration(
      color: AppColors.warningBg,
      borderRadius: BorderRadius.circular(AppRadius.input),
    ),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Icon(Icons.info_outline, color: AppColors.warning),
        const SizedBox(width: 8),
        Expanded(child: Text(text)),
      ],
    ),
  );
}

/// Male / Female as two half-width tiles (Figma). Neither is chosen at first.
class _GenderTiles extends StatelessWidget {
  const _GenderTiles({required this.value, required this.onChanged});

  final String? value;
  final ValueChanged<String> onChanged;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    Widget tile(String g, String label) {
      final selected = value == g;
      final shape = RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(AppRadius.input),
        side: BorderSide(
          color: selected ? AppColors.primary : AppColors.soft,
          width: 2,
        ),
      );
      return Expanded(
        child: Semantics(
          selected: selected,
          inMutuallyExclusiveGroup: true,
          button: true,
          child: Material(
            key: Key('gender-$g'),
            color: selected ? AppColors.soft : AppColors.surface,
            shape: shape,
            child: InkWell(
              customBorder: shape,
              onTap: () => onChanged(g),
              child: ConstrainedBox(
                constraints: const BoxConstraints(minHeight: 56),
                child: Padding(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 8,
                    vertical: 12,
                  ),
                  child: Center(
                    child: Text(
                      label,
                      textAlign: TextAlign.center,
                      style: TextStyle(
                        fontSize: 17,
                        fontWeight: selected ? FontWeight.bold : null,
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
      );
    }

    return Row(
      children: [
        tile('male', l10n.signUpGenderMale),
        const SizedBox(width: 12),
        tile('female', l10n.signUpGenderFemale),
      ],
    );
  }
}

/// The consent box: a ticked checkbox and its sentence, on a soft card
/// (M16, ADR-041). Used by the sign-up and by the one-time consent screen.
class ConsentBox extends StatelessWidget {
  const ConsentBox({
    super.key,
    required this.value,
    required this.text,
    required this.onChanged,
    this.error,
  });

  final bool value;
  final String text;
  final ValueChanged<bool> onChanged;

  /// Shown under the box when the person tried to go on without ticking it.
  final String? error;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Material(
        color: AppColors.soft,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(AppRadius.input),
          side: error == null
              ? BorderSide.none
              : const BorderSide(color: AppColors.alert, width: 2),
        ),
        child: CheckboxListTile(
          key: const Key('consent'),
          value: value,
          onChanged: (v) => onChanged(v ?? false),
          controlAffinity: ListTileControlAffinity.leading,
          activeColor: AppColors.primary,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(AppRadius.input),
          ),
          title: Text(text),
        ),
      ),
      if (error != null) ...[const SizedBox(height: 8), ErrorMessage(error!)],
    ],
  );
}

/// The translated name of a role.
String roleName(AppLocalizations l10n, UserRole role) => switch (role) {
  UserRole.patient => l10n.rolePatient,
  UserRole.doctor => l10n.roleDoctor,
  UserRole.physiotherapist => l10n.rolePhysiotherapist,
};
