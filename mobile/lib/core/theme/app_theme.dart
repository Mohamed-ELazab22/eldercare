import 'package:material_ui/material_ui.dart';

import 'app_colors.dart';

/// The bundled Arabic font (see pubspec.yaml). It also has Latin letters, so
/// brand names and "DDInter" in Arabic text use it too.
const appFontFamily = 'Cairo';

/// The bundled English font (M16). Arabic text in English screens, such as a
/// patient's Arabic name, falls back to [appFontFamily].
const englishFontFamily = 'Inter';

/// The font family for a language: Cairo for Arabic, Inter for English.
String fontFamilyFor(String languageCode) =>
    languageCode == 'en' ? englishFontFamily : appFontFamily;

/// Touch targets in elderly mode (M12): at least 64 dp.
const elderlyTarget = 64.0;

/// The design system's button height (Figma: 56–60 dp). The theme keeps the
/// 48 dp minimum; patient primary actions and the M16 screens use this.
const buttonHeight = 56.0;

/// The extra text size of elderly mode, on top of the phone's own setting.
const elderlyTextFactor = 1.3;

/// Elderly mode never takes the total text size past this (unless the phone
/// itself is set larger).
const maxTextScale = 2.0;

/// Shape tokens of the design system (Figma "Shape").
abstract final class AppRadius {
  static const card = 22.0;
  static const button = 16.0;
  static const input = 14.0;
}

/// The soft card shadow: y 3, blur 12, 6 % black.
const softShadow = [
  BoxShadow(color: Color(0x0F000000), offset: Offset(0, 3), blurRadius: 12),
];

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
/// least 48 dp. [elderly] (M12): darker text, solid borders, no
/// light-grey hints, and touch targets of at least 64 dp. [languageCode]
/// picks the font (M16); Arabic, the app's first language, by default.
ThemeData buildAppTheme({bool elderly = false, String languageCode = 'ar'}) {
  final theme = _baseTheme(languageCode);
  return elderly ? _elderly(theme) : theme;
}

ThemeData _elderly(ThemeData theme) {
  const ink = AppColors.text;
  const target = Size(elderlyTarget, elderlyTarget);
  const solid = BorderSide(color: ink, width: 2);
  final scheme = theme.colorScheme.copyWith(
    onSurfaceVariant: ink,
    outline: ink,
    outlineVariant: ink,
  );
  final buttonShape = RoundedRectangleBorder(
    borderRadius: BorderRadius.circular(AppRadius.button),
  );
  final inputShape = BorderRadius.circular(AppRadius.input);
  return theme.copyWith(
    colorScheme: scheme,
    materialTapTargetSize: MaterialTapTargetSize.padded,
    textTheme: theme.textTheme.apply(bodyColor: ink, displayColor: ink),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(minimumSize: target, shape: buttonShape),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        minimumSize: target,
        shape: buttonShape,
        foregroundColor: AppColors.primary,
        side: const BorderSide(color: AppColors.primary, width: 2),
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
    cardTheme: theme.cardTheme.copyWith(
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(AppRadius.card),
        side: const BorderSide(color: ink, width: 1.5),
      ),
    ),
    dividerTheme: const DividerThemeData(color: ink, thickness: 1),
    inputDecorationTheme: InputDecorationTheme(
      border: OutlineInputBorder(borderRadius: inputShape, borderSide: solid),
      enabledBorder: OutlineInputBorder(
        borderRadius: inputShape,
        borderSide: solid,
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: inputShape,
        borderSide: const BorderSide(color: AppColors.primary, width: 3),
      ),
      filled: true,
      fillColor: AppColors.surface,
      labelStyle: const TextStyle(color: ink),
      hintStyle: const TextStyle(color: ink),
      helperStyle: const TextStyle(color: ink),
    ),
  );
}

ThemeData _baseTheme(String languageCode) {
  const colorScheme = ColorScheme.light(
    primary: AppColors.primary,
    onPrimary: AppColors.surface,
    secondary: AppColors.primary,
    onSecondary: AppColors.surface,
    secondaryContainer: AppColors.soft,
    onSecondaryContainer: AppColors.text,
    surface: AppColors.surface,
    onSurface: AppColors.text,
    onSurfaceVariant: AppColors.muted,
    error: AppColors.alert,
  );

  final family = fontFamilyFor(languageCode);
  final base = ThemeData(
    colorScheme: colorScheme,
    useMaterial3: true,
    fontFamily: family,
    fontFamilyFallback: [
      if (family == englishFontFamily) appFontFamily else englishFontFamily,
    ],
  );
  final buttonShape = RoundedRectangleBorder(
    borderRadius: BorderRadius.circular(AppRadius.button),
  );
  final inputShape = BorderRadius.circular(AppRadius.input);
  const buttonSize = Size(48, 48);
  return base.copyWith(
    scaffoldBackgroundColor: AppColors.background,
    textTheme: base.textTheme.copyWith(
      bodyMedium: base.textTheme.bodyMedium?.copyWith(fontSize: 16),
      bodyLarge: base.textTheme.bodyLarge?.copyWith(fontSize: 18),
    ),
    // M16: no coloured bar; the title sits on the background, as in Figma.
    appBarTheme: AppBarTheme(
      backgroundColor: AppColors.background,
      foregroundColor: AppColors.text,
      surfaceTintColor: Colors.transparent,
      elevation: 0,
      scrolledUnderElevation: 0,
      iconTheme: const IconThemeData(color: AppColors.primary),
      actionsIconTheme: const IconThemeData(color: AppColors.primary),
      titleTextStyle: base.textTheme.titleLarge?.copyWith(
        color: AppColors.text,
        fontWeight: FontWeight.bold,
      ),
    ),
    cardTheme: CardThemeData(
      color: AppColors.surface,
      surfaceTintColor: Colors.transparent,
      elevation: 2,
      shadowColor: const Color(0x40000000),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(AppRadius.card),
      ),
    ),
    chipTheme: base.chipTheme.copyWith(
      backgroundColor: AppColors.soft,
      shape: const StadiumBorder(),
      side: BorderSide.none,
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        minimumSize: buttonSize,
        shape: buttonShape,
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        minimumSize: buttonSize,
        shape: buttonShape,
        foregroundColor: AppColors.primary,
        side: const BorderSide(color: AppColors.primary, width: 2),
      ),
    ),
    textButtonTheme: TextButtonThemeData(
      style: TextButton.styleFrom(minimumSize: const Size(48, 48)),
    ),
    inputDecorationTheme: InputDecorationTheme(
      border: OutlineInputBorder(borderRadius: inputShape),
      enabledBorder: OutlineInputBorder(
        borderRadius: inputShape,
        borderSide: const BorderSide(color: AppColors.soft, width: 2),
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: inputShape,
        borderSide: const BorderSide(color: AppColors.primary, width: 2),
      ),
      filled: true,
      fillColor: AppColors.surface,
    ),
  );
}
