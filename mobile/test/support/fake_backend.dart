import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:eldercare/core/api/api_client.dart';
import 'package:eldercare/core/auth/session.dart';
import 'package:eldercare/core/auth/token_storage.dart';
import 'package:eldercare/core/l10n/language_store.dart';
import 'package:eldercare/features/assistant/assistant_settings.dart';
import 'package:eldercare/features/assistant/speech.dart';
import 'package:eldercare/features/medications/device_settings.dart';
import 'package:eldercare/features/medications/local_reminders.dart';
import 'package:eldercare/features/medications/reminder_setup.dart';
import 'package:eldercare/features/records/document_files.dart';
import 'package:eldercare/features/records/records_models.dart';
import 'package:flutter_riverpod/misc.dart' show Override;

/// One fake HTTP answer. A [Uint8List] body is sent as raw bytes (a file
/// download); any other body is sent as JSON.
class FakeResponse {
  const FakeResponse(this.status, [this.body]);
  final int status;
  final Object? body;

  /// The backend's standard error body.
  factory FakeResponse.error(
    int status,
    String code, [
    Map<String, dynamic> details = const {},
  ]) => FakeResponse(status, {
    'error': {'code': code, 'message': 'x', 'details': details},
  });
}

typedef FakeHandler = FutureOr<FakeResponse> Function(RequestOptions request);

/// A scripted backend: `backend.on('POST', '/auth/login', (r) => ...)`.
/// Records every request, so tests can check what the app sent.
class FakeBackend implements HttpClientAdapter {
  /// Every Home screen polls the notification count, professional homes
  /// load their dashboard (M8), and the reminder refresh loads exercise times
  /// (M12): quiet defaults, so tests about other screens
  /// need not script them. Tests replace them with `on(...)`.
  FakeBackend() {
    on('GET', '/notifications/unread-count', (_) {
      return const FakeResponse(200, {'unread_count': 0});
    });
    on('GET', '/notifications', (_) {
      return const FakeResponse(200, {'items': [], 'unread_count': 0});
    });
    // The patient's exercise times, fetched with every reminder refresh
    // (M12): none unless a test scripts some.
    on('GET', '/me/exercise-occurrences', (_) {
      return const FakeResponse(200, {
        'items': [],
        'timezone': 'Africa/Cairo',
        'server_time': '2026-12-18T09:00:00Z',
      });
    });
    // Today's mind exercise (M13): already done, so the Home card stays
    // hidden unless a test scripts otherwise.
    on('GET', '/me/mind-exercises', (_) {
      return const FakeResponse(200, {
        'date': '2026-12-18',
        'done_games': ['shopping_list', 'pairs', 'money', 'calendar'],
      });
    });
    on('GET', '/dashboard/doctor', (_) {
      return const FakeResponse(200, {
        'low_adherence': [],
        'unanswered_today': [],
        'patients': 0,
        'patients_not_sharing_medications': 0,
      });
    });
    // M14: nobody to follow up unless a test scripts some.
    on('GET', '/dashboard/doctor/follow-up', (_) {
      return const FakeResponse(200, {
        'patients': [],
        'mode': 'model',
        'trained_on': '2026-12-30',
      });
    });
    on('GET', '/dashboard/physiotherapist', (_) {
      return const FakeResponse(200, {
        'high_pain': [],
        'no_answers': [],
        'accepted_referrals': 0,
      });
    });
  }

  final requests = <RequestOptions>[];

  /// Requests no handler answered (each got a 404), as "GET /path".
  final unscripted = <String>[];
  final _handlers = <String, FakeHandler>{};

  void on(String method, String path, FakeHandler handler) =>
      _handlers['$method $path'] = handler;

  /// Requests to one path, for example `calls('/auth/refresh')`.
  List<RequestOptions> calls(String path) =>
      requests.where((r) => r.path == path).toList();

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    requests.add(options);
    // Read the body as a real server would (upload progress, file closed).
    await requestStream?.drain<void>();
    final handler = _handlers['${options.method} ${options.path}'];
    if (handler == null) unscripted.add('${options.method} ${options.path}');
    final response = handler == null
        ? FakeResponse.error(404, 'not_found')
        : await handler(options);
    final body = response.body;
    if (body is Uint8List) {
      return ResponseBody.fromBytes(
        body,
        response.status,
        headers: {
          Headers.contentTypeHeader: ['application/octet-stream'],
        },
      );
    }
    return ResponseBody.fromString(
      response.body == null ? '' : jsonEncode(response.body),
      response.status,
      headers: {
        Headers.contentTypeHeader: [Headers.jsonContentType],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

/// Token storage kept in memory instead of the phone's secure storage.
class MemoryTokenStorage implements TokenStorage {
  MemoryTokenStorage([this.session]);
  Session? session;

  @override
  Future<Session?> read() async => session;

  @override
  Future<void> save(Session session) async => this.session = session;

  @override
  Future<void> clear() async => session = null;
}

/// The saved app language kept in memory instead of the phone's storage.
class MemoryLanguageStore implements LanguageStore {
  MemoryLanguageStore([this.code]);
  String? code;

  @override
  Future<String?> read() async => code;

  @override
  Future<void> save(String languageCode) async => code = languageCode;
}

/// The assistant settings kept in memory instead of the phone's storage.
class MemoryAssistantSettingsStore implements AssistantSettingsStore {
  MemoryAssistantSettingsStore([this.settings = const AssistantSettings()]);
  AssistantSettings settings;
  var saves = 0;

  @override
  Future<AssistantSettings> read() async => settings;

  @override
  Future<void> save(AssistantSettings settings) async {
    saves++;
    this.settings = settings;
  }
}

/// The phone's text-to-speech for tests: records what would be said.
class FakeSpeech implements SpeechAdapter {
  /// Languages with a voice on this "phone".
  final voices = <String>{'ar', 'en'};

  /// Every sentence said, with its language.
  final spoken = <({String text, String language})>[];
  var stops = 0;

  /// When true, the engine "fails" on every sentence.
  var fail = false;

  /// When set, speaking waits for it (to test Stop while reading).
  Completer<void>? hold;

  @override
  Future<bool> hasVoice(String languageCode) async =>
      voices.contains(languageCode);

  @override
  Future<bool> speak(String text, {required String languageCode}) async {
    spoken.add((text: text, language: languageCode));
    await hold?.future;
    return !fail;
  }

  @override
  Future<void> stop() async {
    stops++;
    final h = hold;
    if (h != null && !h.isCompleted) h.complete();
  }
}

/// Document files for widget tests. Only synchronous file calls are used:
/// asynchronous file work started on a widget test's fake clock never
/// finishes. "Opening" only records the call.
class FakeDocumentFiles implements DocumentFiles {
  FakeDocumentFiles() : _root = Directory.systemTemp.createTempSync('docs');

  final Directory _root;
  final opened = <({String path, String mimeType})>[];
  var cleared = 0;

  /// What [open] answers: false means no viewer app on the phone.
  var viewerAvailable = true;

  Directory get _folder => Directory('${_root.path}/documents');

  @override
  Future<Directory> folder() async => _folder..createSync(recursive: true);

  @override
  Future<void> clearAll() async {
    cleared++;
    if (_folder.existsSync()) _folder.deleteSync(recursive: true);
  }

  @override
  Future<String> save(MedicalDocument document, Uint8List bytes) async {
    _folder.createSync(recursive: true);
    final file = File('${_folder.path}/${document.id}.${document.extension}')
      ..writeAsBytesSync(bytes);
    return file.path;
  }

  @override
  Future<String> saveAs(String id, String extension, Uint8List bytes) async {
    _folder.createSync(recursive: true);
    final file = File('${_folder.path}/$id.$extension')
      ..writeAsBytesSync(bytes);
    return file.path;
  }

  @override
  Future<bool> open(String path, String mimeType) async {
    opened.add((path: path, mimeType: mimeType));
    return viewerAvailable;
  }

  /// What the next [pick] returns (null: the user cancelled).
  PickedDocument? nextPick;
  var pickedCleared = 0;
  final _pickedBytes = <String, List<int>>{};

  /// Makes the next [pick] return [name]. [sizeBytes] may claim a larger size
  /// than [bytes] (to test the size check without a 10 MB file).
  PickedDocument pickFile(String name, {List<int>? bytes, int? sizeBytes}) {
    final content = bytes ?? [37, 80, 68, 70, 45]; // "%PDF-"
    final path = '${_root.path}/picked/$name';
    _pickedBytes[path] = content;
    return nextPick = PickedDocument(
      path: path,
      name: name,
      sizeBytes: sizeBytes ?? content.length,
    );
  }

  @override
  Future<PickedDocument?> pick() async => nextPick;

  @override
  Future<MultipartFile> multipartFor(PickedDocument file) async =>
      MultipartFile.fromBytes(_pickedBytes[file.path]!, filename: file.name);

  @override
  Future<void> clearPicked() async => pickedCleared++;
}

/// The phone's notifications for tests: scheduled reminders are kept in
/// [scheduled] (id -> time) instead of the real system.
class FakeLocalReminders implements LocalReminders {
  final scheduled = <int, DateTime>{};
  final texts = <int, ReminderText>{};
  final payloads = <int, String?>{};
  final exactFlags = <int, bool>{};
  var cancelAllCalls = 0;
  var exactAllowed = true;
  var notificationsAllowed = true;

  /// What the permission requests answer.
  var grantNotifications = true;
  var grantExact = true;
  var notificationRequests = 0;
  var exactRequests = 0;

  @override
  Future<void> schedule(
    int id,
    DateTime at,
    ReminderText text, {
    required bool exact,
    String? payload,
  }) async {
    scheduled[id] = at;
    texts[id] = text;
    payloads[id] = payload;
    exactFlags[id] = exact;
  }

  @override
  Future<void> cancel(int id) async => scheduled.remove(id);

  @override
  Future<void> cancelAll() async {
    cancelAllCalls++;
    scheduled.clear();
  }

  @override
  Future<Set<int>> pendingIds() async => scheduled.keys.toSet();

  @override
  Future<bool> canScheduleExact() async => exactAllowed;

  @override
  Future<bool> notificationsEnabled() async => notificationsAllowed;

  @override
  Future<bool> requestNotificationPermission() async {
    notificationRequests++;
    return notificationsAllowed = grantNotifications;
  }

  @override
  Future<bool> requestExactAlarmPermission() async {
    exactRequests++;
    return exactAllowed = grantExact;
  }

  final _taps = StreamController<String?>.broadcast();

  /// Acts as if the patient tapped a notification carrying [payload].
  void tapNotification([String? payload]) => _taps.add(payload);

  @override
  Stream<String?> get taps => _taps.stream;

  /// The payload of the notification that "started" the app, answered once.
  String? launchedWith;

  @override
  Future<String?> launchPayload() async {
    final payload = launchedWith;
    launchedWith = null;
    return payload;
  }
}

/// The phone maker and the settings screens, for widget tests. Records
/// which settings screen would have opened.
class FakeDeviceSettings implements DeviceSettings {
  FakeDeviceSettings({this.maker = 'Google'});

  /// The phone maker ("Xiaomi" for the battery tip).
  String maker;
  final opened = <String>[];

  @override
  Future<String> manufacturer() async => maker;

  @override
  Future<bool> openNotificationSettings() async {
    opened.add('notifications');
    return true;
  }

  @override
  Future<bool> openAutostartSettings() async {
    opened.add('autostart');
    return true;
  }

  @override
  Future<bool> openAppSettings() async {
    opened.add('app');
    return true;
  }
}

/// Provider overrides that point the whole app at [backend] and [storage].
List<Override> fakeServer(
  FakeBackend backend,
  TokenStorage storage, {
  DocumentFiles? documentFiles,
  LocalReminders? reminders,
  LanguageStore? languageStore,
  AssistantSettingsStore? assistantStore,
  SpeechAdapter? speech,
  DeviceSettings? device,
  String phoneZone = 'Africa/Cairo',
}) => [
  deviceSettingsProvider.overrideWithValue(device ?? FakeDeviceSettings()),
  speechAdapterProvider.overrideWithValue(speech ?? FakeSpeech()),
  assistantSettingsStoreProvider.overrideWithValue(
    assistantStore ?? MemoryAssistantSettingsStore(),
  ),
  httpAdapterProvider.overrideWithValue(backend),
  tokenStorageProvider.overrideWithValue(storage),
  languageStoreProvider.overrideWithValue(
    languageStore ?? MemoryLanguageStore(),
  ),
  documentFilesProvider.overrideWithValue(documentFiles ?? FakeDocumentFiles()),
  localRemindersProvider.overrideWithValue(reminders ?? FakeLocalReminders()),
  // The phone's zone is the same as the test patient's profile zone unless
  // a test says otherwise.
  deviceTimezoneProvider.overrideWith((_) async => phoneZone),
];

Map<String, dynamic> userJson(UserRole role, {String id = 'u1'}) => {
  'id': id,
  'email': '${role.apiName}@example.test',
  'role': role.apiName,
};

/// A token response as the backend returns it.
Map<String, dynamic> tokensJson(
  String access,
  String refresh, {
  UserRole role = UserRole.patient,
}) => {
  'access_token': access,
  'refresh_token': refresh,
  'token_type': 'bearer',
  'expires_in': 900,
  'user': userJson(role),
};

Session session(
  String access,
  String refresh, {
  UserRole role = UserRole.patient,
}) => Session.fromJson(tokensJson(access, refresh, role: role));

/// The bearer token a request was sent with.
String? bearer(RequestOptions r) =>
    (r.headers['Authorization'] as String?)?.replaceFirst('Bearer ', '');
