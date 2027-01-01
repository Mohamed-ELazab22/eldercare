import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import '../../core/auth/session.dart';

/// The "Assistant and display" settings (M12, ADR-038). They are kept on the
/// phone only; nothing is sent to the server. Like the app language, they are
/// a setting of the phone and stay after logout.
class AssistantSettings {
  const AssistantSettings({
    this.elderlyMode = false,
    this.voiceOn,
    this.sayNames = false,
    this.largerTextAsked = false,
    this.mindGames = true,
    this.mindSkippedDay,
    this.noorIntroduced = false,
    this.permissionsAsked = false,
    this.batteryTipSeen = false,
  });

  /// Larger text, higher contrast, bigger buttons, simpler patient Home.
  /// Off by default.
  final bool elderlyMode;

  /// Whether the assistant speaks. Null until the user changes it: then it
  /// is on for patients and off for doctors and physiotherapists.
  final bool? voiceOn;

  /// Whether the assistant says medicine and exercise names. Off by default:
  /// without it, it only says "your medicine" / "your exercises".
  final bool sayNames;

  /// Whether the patient was already asked "Would you like larger text?"
  /// (asked once, on the first launch).
  final bool largerTextAsked;

  /// The daily mind exercise card on the patient's Home (M13, ADR-039). On
  /// by default (decision D5); the patient can turn it off.
  final bool mindGames;

  /// The day (yyyy-mm-dd, the phone's date) the patient tapped "Not today",
  /// so the card stays away until tomorrow.
  final String? mindSkippedDay;

  /// Whether Noor already said «أنا نور، بفكّرك بمواعيدك، والدكتور هو اللي بيقرر»
  /// on this phone (M16, D1): she says it once, before her first sentence.
  final bool noorIntroduced;

  /// Whether the patient was already asked, on the first launch, to allow
  /// notifications and exact alarms (phone test, 2027-01-01). Asked once;
  /// after that the notices on Home lead to the settings.
  final bool permissionsAsked;

  /// Whether the one-time tip for Xiaomi, Redmi and POCO phones (Autostart,
  /// battery "No restrictions") was closed.
  final bool batteryTipSeen;

  bool voiceFor(UserRole role) => voiceOn ?? role == UserRole.patient;

  AssistantSettings copyWith({
    bool? elderlyMode,
    bool? voiceOn,
    bool? sayNames,
    bool? largerTextAsked,
    bool? mindGames,
    String? mindSkippedDay,
    bool? noorIntroduced,
    bool? permissionsAsked,
    bool? batteryTipSeen,
  }) => AssistantSettings(
    elderlyMode: elderlyMode ?? this.elderlyMode,
    voiceOn: voiceOn ?? this.voiceOn,
    sayNames: sayNames ?? this.sayNames,
    largerTextAsked: largerTextAsked ?? this.largerTextAsked,
    mindGames: mindGames ?? this.mindGames,
    mindSkippedDay: mindSkippedDay ?? this.mindSkippedDay,
    noorIntroduced: noorIntroduced ?? this.noorIntroduced,
    permissionsAsked: permissionsAsked ?? this.permissionsAsked,
    batteryTipSeen: batteryTipSeen ?? this.batteryTipSeen,
  );

  Map<String, dynamic> toJson() => {
    'elderly_mode': elderlyMode,
    if (voiceOn != null) 'voice_on': voiceOn,
    'say_names': sayNames,
    'larger_text_asked': largerTextAsked,
    'mind_games': mindGames,
    if (mindSkippedDay != null) 'mind_skipped_day': mindSkippedDay,
    'noor_introduced': noorIntroduced,
    'permissions_asked': permissionsAsked,
    'battery_tip_seen': batteryTipSeen,
  };

  /// Anything missing or of the wrong type falls back to the default.
  factory AssistantSettings.fromJson(Map<String, dynamic> json) {
    bool flag(String key) => json[key] is bool && json[key] as bool;
    return AssistantSettings(
      elderlyMode: flag('elderly_mode'),
      voiceOn: json['voice_on'] is bool ? json['voice_on'] as bool : null,
      sayNames: flag('say_names'),
      largerTextAsked: flag('larger_text_asked'),
      // On unless the patient turned it off.
      mindGames: json['mind_games'] is! bool || json['mind_games'] as bool,
      mindSkippedDay: json['mind_skipped_day'] is String
          ? json['mind_skipped_day'] as String
          : null,
      noorIntroduced: flag('noor_introduced'),
      permissionsAsked: flag('permissions_asked'),
      batteryTipSeen: flag('battery_tip_seen'),
    );
  }

  @override
  bool operator ==(Object other) =>
      other is AssistantSettings &&
      other.elderlyMode == elderlyMode &&
      other.voiceOn == voiceOn &&
      other.sayNames == sayNames &&
      other.largerTextAsked == largerTextAsked &&
      other.mindGames == mindGames &&
      other.mindSkippedDay == mindSkippedDay &&
      other.noorIntroduced == noorIntroduced &&
      other.permissionsAsked == permissionsAsked &&
      other.batteryTipSeen == batteryTipSeen;

  @override
  String toString() => toJson().toString();

  @override
  int get hashCode => Object.hash(
    elderlyMode,
    voiceOn,
    sayNames,
    largerTextAsked,
    mindGames,
    mindSkippedDay,
    noorIntroduced,
    permissionsAsked,
    batteryTipSeen,
  );
}

/// Where the settings are kept. Tests use a memory store.
abstract class AssistantSettingsStore {
  Future<AssistantSettings> read();

  Future<void> save(AssistantSettings settings);
}

/// Uses the secure storage the app already has (as `SecureLanguageStore`
/// does), so no new storage package is needed.
class SecureAssistantSettingsStore implements AssistantSettingsStore {
  SecureAssistantSettingsStore([this._storage = const FlutterSecureStorage()]);

  final FlutterSecureStorage _storage;

  static const _key = 'assistant_settings';

  @override
  Future<AssistantSettings> read() async {
    try {
      final raw = await _storage
          .read(key: _key)
          .timeout(const Duration(seconds: 2));
      if (raw == null) return const AssistantSettings();
      return AssistantSettings.fromJson(
        jsonDecode(raw) as Map<String, dynamic>,
      );
    } catch (_) {
      // Unreadable or damaged storage must never stop the app from
      // starting: use the defaults.
      return const AssistantSettings();
    }
  }

  @override
  Future<void> save(AssistantSettings settings) async {
    try {
      await _storage.write(key: _key, value: jsonEncode(settings.toJson()));
    } catch (_) {
      // Not saved: the app still works, it just will not remember the choice.
    }
  }
}

final assistantSettingsStoreProvider = Provider<AssistantSettingsStore>(
  (ref) => SecureAssistantSettingsStore(),
);

/// The settings read in `main()` before the first frame, so elderly mode
/// applies from the first screen.
final savedAssistantSettingsProvider = Provider<AssistantSettings>(
  (ref) => const AssistantSettings(),
);

/// The current settings. Every change is shown at once and saved.
class AssistantSettingsNotifier extends Notifier<AssistantSettings> {
  @override
  AssistantSettings build() => ref.read(savedAssistantSettingsProvider);

  void update(AssistantSettings settings) {
    state = settings;
    // Not awaited: the screen changes at once; saving is best effort.
    ref.read(assistantSettingsStoreProvider).save(settings);
  }
}

final assistantSettingsProvider =
    NotifierProvider<AssistantSettingsNotifier, AssistantSettings>(
      AssistantSettingsNotifier.new,
    );
