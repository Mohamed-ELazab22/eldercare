import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/auth/session.dart';
import '../../l10n/app_localizations.dart';
import '../auth/auth_controller.dart';

import 'profile_models.dart';
import 'profile_repository.dart';

/// The patient's gender for the Egyptian Arabic second-person forms
/// («اسأل / اسألي»): 'female' or 'male'; masculine when the profile has none
/// or is not loaded yet (decided 2026-12-30). Wording that reads naturally
/// without gender stays neutral and does not use this.
String genderOf(Profile? profile) => switch (profile) {
  PatientProfile(gender: 'female') => 'female',
  _ => 'male',
};

/// For build methods: rebuilds when the profile loads.
String patientGender(WidgetRef ref) =>
    genderOf(ref.watch(myProfileProvider).value);

/// The Save button's label: «سجّل» / «سجّلي» for a patient, «حفظ» for a
/// doctor or physiotherapist (English: Save). For screens patients and
/// professionals share, so it reads the signed-in role.
String saveLabel(BuildContext context) {
  final container = ProviderScope.containerOf(context, listen: false);
  final l10n = AppLocalizations.of(context);
  final auth = container.read(authControllerProvider);
  if (auth is SignedIn && auth.user.role == UserRole.patient) {
    final female =
        genderOf(container.read(myProfileProvider).value) == 'female';
    return l10n.saveFor(female ? 'patientFemale' : 'patient');
  }
  return l10n.saveFor('other');
}
