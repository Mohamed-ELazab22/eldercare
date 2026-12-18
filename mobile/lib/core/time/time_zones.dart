import 'package:timezone/data/latest.dart' as tz_data;
import 'package:timezone/timezone.dart' as tz;

/// The time-zone database (from the `timezone` package), loaded once.
///
/// Medication times are shown and scheduled in the patient's PROFILE time
/// zone, which wins over the phone's zone (M4 decision 4).
bool _loaded = false;

void ensureTimeZones() {
  if (_loaded) return;
  tz_data.initializeTimeZones();
  _loaded = true;
}

/// The zone called [name] (for example "Africa/Cairo"); UTC if the name is
/// unknown, so a bad value never stops the app.
tz.Location locationFor(String name) {
  ensureTimeZones();
  try {
    return tz.getLocation(name);
  } on tz.LocationNotFoundException {
    return tz.UTC;
  }
}

/// Whether the database knows [name]. The bundled database leaves out
/// alias names (for example "Egypt" for "Africa/Cairo").
bool isKnownZone(String name) {
  ensureTimeZones();
  return tz.timeZoneDatabase.locations.containsKey(name);
}

/// [instant] as local time in [zone].
tz.TZDateTime inZone(DateTime instant, String zone) =>
    tz.TZDateTime.from(instant, locationFor(zone));
