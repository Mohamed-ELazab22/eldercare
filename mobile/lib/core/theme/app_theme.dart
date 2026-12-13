import 'package:material_ui/material_ui.dart';

import 'app_colors.dart';

/// The bundled font family (see pubspec.yaml), used for Arabic and English.
const appFontFamily = 'Cairo';

/// One theme for all roles. Body text is at least 16 sp and touch targets at least 48 dp.
ThemeData buildAppTheme() {
  const colorScheme = ColorScheme.light(
    primary: AppColors.forestGreen,
    onPrimary: AppColors.white,
    secondary: AppColors.forestGreen,
    onSecondary: AppColors.white,
    secondaryContainer: AppColors.softSage,
    onSecondaryContainer: AppColors.darkText,
    surface: AppColors.white,
    onSurface: AppColors.darkText,
    error: AppColors.statusError,
  );

  final base = ThemeData(
    colorScheme: colorScheme,
    useMaterial3: true,
    fontFamily: appFontFamily,
  );
  return base.copyWith(
    scaffoldBackgroundColor: AppColors.warmSand,
    textTheme: base.textTheme.copyWith(
      bodyMedium: base.textTheme.bodyMedium?.copyWith(fontSize: 16),
      bodyLarge: base.textTheme.bodyLarge?.copyWith(fontSize: 18),
    ),
    appBarTheme: const AppBarTheme(
      backgroundColor: AppColors.forestGreen,
      foregroundColor: AppColors.white,
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(minimumSize: const Size(48, 48)),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(minimumSize: const Size(48, 48)),
    ),
    textButtonTheme: TextButtonThemeData(
      style: TextButton.styleFrom(minimumSize: const Size(48, 48)),
    ),
    inputDecorationTheme: const InputDecorationTheme(
      border: OutlineInputBorder(),
      filled: true,
      fillColor: AppColors.white,
    ),
  );
}
