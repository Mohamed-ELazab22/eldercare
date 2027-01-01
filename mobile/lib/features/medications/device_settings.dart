import 'package:flutter/foundation.dart'
    show TargetPlatform, defaultTargetPlatform;
import 'package:flutter/services.dart' show MethodChannel;
import 'package:flutter_riverpod/flutter_riverpod.dart';

/// The phone maker, and the Android settings screens that help reminders
/// arrive (phone test, 2027-01-01). Uses the app's own small channel
/// (`MainActivity.kt`), so no new package is needed. Tests use a fake.
abstract class DeviceSettings {
  /// The phone maker as Android reports it, for example "Xiaomi".
  Future<String> manufacturer();

  /// The app's notification settings. False if nothing could be opened.
  Future<bool> openNotificationSettings();

  /// Xiaomi's Autostart list (the app info page on other phones).
  Future<bool> openAutostartSettings();

  /// The app info page (battery saver on Xiaomi phones).
  Future<bool> openAppSettings();
}

/// Xiaomi, Redmi and POCO phones (MIUI / HyperOS) stop apps in the
/// background unless Autostart is on and the battery saver has no
/// restrictions.
bool isXiaomiFamily(String manufacturer) => const {
  'xiaomi',
  'redmi',
  'poco',
}.contains(manufacturer.trim().toLowerCase());

class ChannelDeviceSettings implements DeviceSettings {
  static const _channel = MethodChannel('eldercare/device');

  bool get _isAndroid => defaultTargetPlatform == TargetPlatform.android;

  Future<T?> _call<T>(String method) async {
    if (!_isAndroid) return null;
    try {
      return await _channel.invokeMethod<T>(method);
    } catch (_) {
      return null;
    }
  }

  @override
  Future<String> manufacturer() async => await _call<String>('manufacturer') ?? '';

  @override
  Future<bool> openNotificationSettings() async =>
      await _call<bool>('openNotificationSettings') ?? false;

  @override
  Future<bool> openAutostartSettings() async =>
      await _call<bool>('openAutostartSettings') ?? false;

  @override
  Future<bool> openAppSettings() async =>
      await _call<bool>('openAppSettings') ?? false;
}

final deviceSettingsProvider = Provider<DeviceSettings>(
  (ref) => ChannelDeviceSettings(),
);

/// The phone maker, read once.
final manufacturerProvider = FutureProvider<String>(
  (ref) => ref.watch(deviceSettingsProvider).manufacturer(),
);
