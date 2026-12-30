import 'package:flutter_riverpod/flutter_riverpod.dart';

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
