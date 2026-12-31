import 'patient_gender.dart';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/l10n/locale_provider.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../auth/validators.dart';
import 'profile_models.dart';
import 'profile_repository.dart';
import 'profile_screen.dart' show genderLabel, languageLabel;

/// FR-004: edit the profile. Role and email cannot be changed here.
class EditProfileScreen extends ConsumerWidget {
  const EditProfileScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final profile = ref.watch(myProfileProvider);
    return Scaffold(
      appBar: AppBar(title: AppBarTitle(l10n.editProfile)),
      body: SafeArea(
        child: profile.when(
          loading: () => const LoadingView(),
          error: (e, _) => ErrorView(
            message: errorMessage(l10n, e),
            onRetry: () => ref.invalidate(myProfileProvider),
          ),
          data: (p) => switch (p) {
            PatientProfile() => _PatientForm(profile: p),
            ProviderProfile() => _ProviderForm(profile: p),
          },
        ),
      ),
    );
  }
}

/// Shared save logic: shows the submitting state and a translated error.
mixin _SaveState<T extends ConsumerStatefulWidget> on ConsumerState<T> {
  final form = GlobalKey<FormState>();
  bool saving = false;
  String? error;

  Future<void> save(Future<void> Function() call) async {
    if (!form.currentState!.validate()) return;
    final l10n = AppLocalizations.of(context);
    setState(() {
      saving = true;
      error = null;
    });
    try {
      await call();
      ref.invalidate(myProfileProvider);
      if (!mounted) return;
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(l10n.saved)));
      context.pop();
    } catch (e) {
      if (mounted) setState(() => error = errorMessage(l10n, e));
    } finally {
      if (mounted) setState(() => saving = false);
    }
  }

  List<Widget> saveButton(AppLocalizations l10n) => [
    const SizedBox(height: 16),
    if (error != null) ...[ErrorMessage(error!), const SizedBox(height: 16)],
    SubmitButton(
      key: const Key('save-profile'),
      label: saveLabel(context),
      busy: saving,
      onPressed: onSave,
      height: 56,
    ),
  ];

  void onSave();
}

final _phone = RegExp(r'^\+?[0-9][0-9 -]{5,18}$');

class _PatientForm extends ConsumerStatefulWidget {
  const _PatientForm({required this.profile});
  final PatientProfile profile;

  @override
  ConsumerState<_PatientForm> createState() => _PatientFormState();
}

class _PatientFormState extends ConsumerState<_PatientForm>
    with _SaveState<_PatientForm> {
  late final _fullName = TextEditingController(text: widget.profile.fullName);
  late final _contactName = TextEditingController(
    text: widget.profile.emergencyContact?.name,
  );
  late final _contactPhone = TextEditingController(
    text: widget.profile.emergencyContact?.phone,
  );
  late final _contactRelationship = TextEditingController(
    text: widget.profile.emergencyContact?.relationship,
  );
  late DateTime? _birth = widget.profile.dateOfBirth;
  late String? _gender = widget.profile.gender;
  late String _language = widget.profile.preferredLanguage;
  late String _timezone = widget.profile.timezone;

  @override
  void dispose() {
    for (final c in [
      _fullName,
      _contactName,
      _contactPhone,
      _contactRelationship,
    ]) {
      c.dispose();
    }
    super.dispose();
  }

  bool get _hasContact =>
      _contactName.text.trim().isNotEmpty ||
      _contactPhone.text.trim().isNotEmpty ||
      _contactRelationship.text.trim().isNotEmpty;

  @override
  void onSave() => save(() async {
    final relationship = _contactRelationship.text.trim();
    await ref.read(profileRepositoryProvider).updatePatient({
      'full_name': _fullName.text.trim(),
      'date_of_birth': _birth == null
          ? null
          : DateFormat('yyyy-MM-dd').format(_birth!),
      'gender': _gender,
      'preferred_language': _language,
      'timezone': _timezone,
      // Empty contact fields clear the contact.
      'emergency_contact': _hasContact
          ? {
              'name': _contactName.text.trim(),
              'phone': _contactPhone.text.trim(),
              'relationship': relationship.isEmpty ? null : relationship,
            }
          : null,
    });
    // The saved language becomes the app language.
    ref.read(localeProvider.notifier).setLocale(Locale(_language));
  });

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

  String? _contactValidator(String? value) {
    if (!_hasContact) return null;
    if ((value ?? '').trim().isEmpty) {
      return AppLocalizations.of(context).validationContactIncomplete;
    }
    return null;
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final locale = Localizations.localeOf(context).toLanguageTag();
    final zones = {...commonTimezones, _timezone}.toList();
    return Form(
      key: form,
      child: ListView(
        padding: AppSpace.screen,
        children: [
          TextFormField(
            key: const Key('full-name'),
            controller: _fullName,
            decoration: InputDecoration(labelText: l10n.fullNameLabel),
            validator: (v) => validateFullName(l10n, v),
          ),
          const SizedBox(height: 24),
          Text(l10n.fieldDateOfBirth, style: _titleStyle(context)),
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
                  tooltip: l10n.clearValue,
                  onPressed: () => setState(() => _birth = null),
                  icon: const Icon(Icons.clear),
                ),
            ],
          ),
          const SizedBox(height: 24),
          Text(l10n.fieldGender, style: _titleStyle(context)),
          RadioGroup<String?>(
            groupValue: _gender,
            onChanged: (v) => setState(() => _gender = v),
            child: Column(
              children: [
                for (final g in const ['male', 'female', null])
                  RadioListTile<String?>(
                    key: Key('gender-${g ?? 'none'}'),
                    value: g,
                    title: Text(genderLabel(l10n, g)),
                  ),
              ],
            ),
          ),
          const SizedBox(height: 16),
          Text(l10n.fieldLanguage, style: _titleStyle(context)),
          RadioGroup<String>(
            groupValue: _language,
            onChanged: (v) => setState(() => _language = v!),
            child: Column(
              children: [
                for (final code in const ['ar', 'en'])
                  RadioListTile<String>(
                    key: Key('language-$code'),
                    value: code,
                    title: Text(languageLabel(l10n, code)),
                  ),
              ],
            ),
          ),
          const SizedBox(height: 16),
          DropdownButtonFormField<String>(
            key: const Key('timezone'),
            initialValue: _timezone,
            isExpanded: true,
            decoration: InputDecoration(labelText: l10n.fieldTimezone),
            items: [
              for (final z in zones)
                DropdownMenuItem(
                  value: z,
                  child: Text(z, textDirection: TextDirection.ltr),
                ),
            ],
            onChanged: (v) => setState(() => _timezone = v!),
          ),
          const SizedBox(height: 24),
          Text(l10n.emergencyContactTitle, style: _titleStyle(context)),
          const SizedBox(height: 8),
          TextFormField(
            key: const Key('contact-name'),
            controller: _contactName,
            decoration: InputDecoration(labelText: l10n.fieldContactName),
            validator: (v) =>
                _contactValidator(v) ??
                (_hasContact ? validateFullName(l10n, v) : null),
          ),
          const SizedBox(height: 16),
          TextFormField(
            key: const Key('contact-phone'),
            controller: _contactPhone,
            decoration: InputDecoration(labelText: l10n.fieldContactPhone),
            keyboardType: TextInputType.phone,
            textDirection: TextDirection.ltr,
            validator: (v) {
              final missing = _contactValidator(v);
              if (missing != null || !_hasContact) return missing;
              return _phone.hasMatch(v!.trim()) ? null : l10n.validationPhone;
            },
          ),
          const SizedBox(height: 16),
          TextFormField(
            key: const Key('contact-relationship'),
            controller: _contactRelationship,
            decoration: InputDecoration(
              labelText: l10n.fieldContactRelationship,
            ),
            validator: (v) =>
                (v ?? '').trim().length > 60 ? l10n.validationMax60 : null,
          ),
          ...saveButton(l10n),
        ],
      ),
    );
  }
}

class _ProviderForm extends ConsumerStatefulWidget {
  const _ProviderForm({required this.profile});
  final ProviderProfile profile;

  @override
  ConsumerState<_ProviderForm> createState() => _ProviderFormState();
}

class _ProviderFormState extends ConsumerState<_ProviderForm>
    with _SaveState<_ProviderForm> {
  late final _fullName = TextEditingController(text: widget.profile.fullName);
  late final _institution = TextEditingController(
    text: widget.profile.demoInstitution,
  );
  late String? _specialty = widget.profile.specialty;

  @override
  void dispose() {
    _fullName.dispose();
    _institution.dispose();
    super.dispose();
  }

  @override
  void onSave() => save(() async {
    final institution = _institution.text.trim();
    await ref.read(profileRepositoryProvider).updateProvider({
      'full_name': _fullName.text.trim(),
      'specialty': _specialty,
      'demo_institution': institution.isEmpty ? null : institution,
    });
  });

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Form(
      key: form,
      child: ListView(
        padding: AppSpace.screen,
        children: [
          TextFormField(
            key: const Key('full-name'),
            controller: _fullName,
            decoration: InputDecoration(labelText: l10n.fullNameLabel),
            validator: (v) => validateFullName(l10n, v),
          ),
          const SizedBox(height: 16),
          DropdownButtonFormField<String>(
            key: const Key('specialty'),
            initialValue: _specialty,
            isExpanded: true,
            decoration: InputDecoration(labelText: l10n.fieldSpecialty),
            items: [
              for (final code in specialtiesFor(widget.profile.role))
                DropdownMenuItem(
                  value: code,
                  child: Text(specialtyLabel(l10n, code)),
                ),
            ],
            onChanged: (v) => setState(() => _specialty = v),
          ),
          const SizedBox(height: 16),
          TextFormField(
            key: const Key('institution'),
            controller: _institution,
            decoration: InputDecoration(labelText: l10n.fieldInstitution),
            validator: (v) {
              final value = (v ?? '').trim();
              if (value.isEmpty) return null; // optional until completion
              return value.length < 2 || value.length > 120
                  ? l10n.validationNameLength
                  : null;
            },
          ),
          ...saveButton(l10n),
        ],
      ),
    );
  }
}

TextStyle? _titleStyle(BuildContext context) =>
    Theme.of(context).textTheme.titleMedium;
