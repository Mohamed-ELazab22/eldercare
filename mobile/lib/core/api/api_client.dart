import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

/// Backend base URL. Override at build time:
///   flutter run --dart-define=API_BASE_URL=http://192.168.1.10:8000/api/v1
/// The default 10.0.2.2 is how the Android emulator reaches the host computer.
const apiBaseUrl = String.fromEnvironment(
  'API_BASE_URL',
  defaultValue: 'http://10.0.2.2:8000/api/v1',
);

/// One shared Dio instance. Authentication (token refresh) is added in M1.
final dioProvider = Provider<Dio>((ref) {
  return Dio(
    BaseOptions(
      baseUrl: apiBaseUrl,
      connectTimeout: const Duration(seconds: 5),
      receiveTimeout: const Duration(seconds: 10),
      responseType: ResponseType.json,
    ),
  );
});
