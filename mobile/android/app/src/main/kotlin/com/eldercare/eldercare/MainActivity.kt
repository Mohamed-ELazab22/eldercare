package com.eldercare.eldercare

import android.content.ComponentName
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

/**
 * Adds one small channel, "eldercare/device", so the app can tell which phone maker it runs on
 * (for the Xiaomi / Redmi tip) and open the right settings screen for reminders. Nothing is
 * read or changed by itself: each settings screen is only opened for the patient to decide.
 */
class MainActivity : FlutterActivity() {
    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "eldercare/device")
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "manufacturer" -> result.success(Build.MANUFACTURER ?: "")
                    "openNotificationSettings" -> result.success(openNotificationSettings())
                    "openAutostartSettings" -> result.success(openAutostartSettings())
                    "openAppSettings" -> result.success(openAppSettings())
                    else -> result.notImplemented()
                }
            }
    }

    /** The app's own notification settings (Android 8+), else its app info page. */
    private fun openNotificationSettings(): Boolean {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val intent = Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                .putExtra(Settings.EXTRA_APP_PACKAGE, packageName)
            if (tryStart(intent)) return true
        }
        return openAppSettings()
    }

    /** MIUI / HyperOS "Autostart" list; on other phones (or if it moved), the app info page. */
    private fun openAutostartSettings(): Boolean {
        val intent = Intent().setComponent(
            ComponentName(
                "com.miui.securitycenter",
                "com.miui.permcenter.autostart.AutoStartManagementActivity",
            ),
        )
        return tryStart(intent) || openAppSettings()
    }

    /** The app info page, where Xiaomi phones show "Battery saver" and "Autostart". */
    private fun openAppSettings(): Boolean = tryStart(
        Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", packageName, null)),
    )

    private fun tryStart(intent: Intent): Boolean = try {
        startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        true
    } catch (e: Exception) {
        false
    }
}
