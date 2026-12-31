import '../../core/text/names.dart';
import '../../core/time/time_zones.dart';
import '../../l10n/app_localizations.dart';
import '../profile/profile_models.dart';

/// The Home greeting (M16, item 5): «صباح الخير يا أ/ محمود» / "Good morning,
/// Mr. Mahmoud"; «د/» / "Dr." for a doctor or physiotherapist. The first name
/// only; the part of the day in the patient's profile time zone (the
/// phone's time for professionals, who have no time-zone field).
String homeGreeting(AppLocalizations l10n, Profile profile, DateTime now) {
  final name = firstName(profile.fullName);
  return switch (profile) {
    PatientProfile(:final gender, :final timezone) => l10n.greeting(
      dayPart(inZone(now, timezone)),
      patientTitled(l10n, name, gender),
    ),
    _ => l10n.greeting(dayPart(now.toLocal()), doctorTitled(l10n, name)),
  };
}
