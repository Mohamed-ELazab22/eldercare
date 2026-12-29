import 'package:material_ui/material_ui.dart';

import 'app_colors.dart';

/// The bundled font family (see pubspec.yaml), used for Arabic and English.
const appFontFamily = 'Cairo';

/// Touch targets in elderly mode (M12): at least 64 dp.
const elderlyTarget = 64.0;

/// The extra text size of elderly mode, on top of the phone's own setting.
const elderlyTextFactor = 1.3;

/// Elderly mode never takes the total text size past this (unless the phone
/// itself is set larger).
const maxTextScale = 2.0;

/// The text scale to use: the phone's own, times [elderlyTextFactor] in
/// elderly mode, capped at [maxTextScale]. Never smaller than the phone's.
double effectiveTextScale(double phone, {required bool elderly}) {
  if (!elderly) return phone;
  final scaled = phone * elderlyTextFactor;
  return scaled > maxTextScale
      ? (phone > maxTextScale ? phone : maxTextScale)
      : scaled;
}

/// One theme for all roles. Body text is at least 16 sp and touch targets at
/// least 48 dp. [elderly] (M12): darker text, solid borders, no light-grey
/// hints, and touch targets of at least 64 dp.
ThemeData buildAppTheme({bool elderly = false}) {
  final theme = _baseTheme();
  return elderly ? _elderly(theme) : theme;
}

ThemeData _elderly(ThemeData theme) {
  const ink = AppColors.darkText;
  const target = Size(elderlyTarget, elderlyTarget);
  const solid = BorderSide(color: ink, width: 2);
  final scheme = theme.colorScheme.copyWith(
    onSurfaceVariant: ink,
    outline: ink,
    outlineVariant: ink,
  );
  return theme.copyWith(
    colorScheme: scheme,
    materialTapTargetSize: MaterialTapTargetSize.padded,
    textTheme: theme.textTheme.apply(bodyColor: ink, displayColor: ink),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(minimumSize: target),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        minimumSize: target,
        foregroundColor: AppColors.forestGreen,
        side: const BorderSide(color: AppColors.forestGreen, width: 2),
      ),
    ),
    textButtonTheme: TextButtonThemeData(
      style: TextButton.styleFrom(minimumSize: target),
    ),
    iconButtonTheme: IconButtonThemeData(
      style: IconButton.styleFrom(minimumSize: target),
    ),
    listTileTheme: const ListTileThemeData(minTileHeight: elderlyTarget),
    chipTheme: theme.chipTheme.copyWith(side: solid),
    cardTheme: CardThemeData(
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: const BorderSide(color: ink, width: 1.5),
      ),
    ),
    dividerTheme: const DividerThemeData(color: ink, thickness: 1),
    inputDecorationTheme: const InputDecorationTheme(
      border: OutlineInputBorder(borderSide: solid),
      enabledBorder: OutlineInputBorder(borderSide: solid),
      focusedBorder: OutlineInputBorder(
        borderSide: BorderSide(color: AppColors.forestGreen, width: 3),
      ),
      filled: true,
      fillColor: AppColors.white,
      labelStyle: TextStyle(color: ink),
      hintStyle: TextStyle(color: ink),
      helperStyle: TextStyle(color: ink),
    ),
  );
}

ThemeData _baseTheme() {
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
