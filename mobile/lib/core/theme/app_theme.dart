import 'package:material_ui/material_ui.dart';

import 'app_colors.dart';
import 'app_spacing.dart';
import '../widgets/main_background.dart';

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

/// The type scale (M16 polish), the same steps in Arabic and English:
/// display 28 > title 24 > app bar 22 > section 20 > card title 18 >
/// body 17 > caption 14. Body text is never below 17.
abstract final class TypeScale {
  static const display = 28.0;
  static const title = 24.0;
  static const appBarTitle = 22.0;
  static const section = 20.0;
  static const cardTitle = 18.0;
  static const body = 17.0;
  static const caption = 14.0;
}

/// Line height for a size: more for small text than for headings, and more
/// for Arabic (Cairo), whose letters and marks need room above and below.
double _lineHeight(double size, String languageCode) {
  final english = size >= TypeScale.section
      ? 1.3
      : size >= TypeScale.body
      ? 1.45
      : 1.4;
  return languageCode == 'en' ? english : english + 0.15;
}

TextStyle _style(double size, FontWeight weight, double height) => TextStyle(
  fontSize: size,
  fontWeight: weight,
  height: height,
  // Extra line height goes equally above and below, so single lines stay
  // centred in buttons and chips.
  leadingDistribution: TextLeadingDistribution.even,
);

/// Every text role with an explicit size, weight and line height, so that
/// screens get the same steps whatever role they use.
TextTheme appTextTheme(TextTheme base, String languageCode) {
  TextStyle? role(TextStyle? style, double size, FontWeight weight) =>
      style?.merge(_style(size, weight, _lineHeight(size, languageCode)));
  const regular = FontWeight.w400;
  const semi = FontWeight.w600;
  const bold = FontWeight.w700;
  return base.copyWith(
    displayLarge: role(base.displayLarge, 40, bold),
    displayMedium: role(base.displayMedium, 34, bold),
    displaySmall: role(base.displaySmall, 30, bold),
    headlineLarge: role(base.headlineLarge, 30, bold),
    headlineMedium: role(base.headlineMedium, TypeScale.display, bold),
    headlineSmall: role(base.headlineSmall, TypeScale.title, bold),
    titleLarge: role(base.titleLarge, TypeScale.section, bold),
    titleMedium: role(base.titleMedium, TypeScale.cardTitle, semi),
    titleSmall: role(base.titleSmall, TypeScale.body, semi),
    bodyLarge: role(base.bodyLarge, TypeScale.cardTitle, regular),
    bodyMedium: role(base.bodyMedium, TypeScale.body, regular),
    bodySmall: role(base.bodySmall, TypeScale.caption, regular),
    labelLarge: role(base.labelLarge, 16, semi),
    labelMedium: role(base.labelMedium, TypeScale.caption, semi),
    labelSmall: role(base.labelSmall, 13, semi),
  );
}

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
    // The background gradient (Figma) is painted behind every page by the
    // page transitions below, so Scaffolds and app bars are transparent.
    scaffoldBackgroundColor: Colors.transparent,
    pageTransitionsTheme: PageTransitionsTheme(
      builders: {
        for (final MapEntry(:key, :value)
            in const PageTransitionsTheme().builders.entries)
          key: BackgroundPageTransitionsBuilder(value),
      },
    ),
    textTheme: appTextTheme(base.textTheme, languageCode),
    // M16: no coloured bar; the title sits on the background, as in Figma.
    appBarTheme: AppBarTheme(
      backgroundColor: Colors.transparent,
      foregroundColor: AppColors.text,
      surfaceTintColor: Colors.transparent,
      elevation: 0,
      scrolledUnderElevation: 0,
      iconTheme: const IconThemeData(color: AppColors.primary),
      actionsIconTheme: const IconThemeData(color: AppColors.primary),
      titleTextStyle:
          _style(
            TypeScale.appBarTitle,
            FontWeight.bold,
            _lineHeight(TypeScale.appBarTitle, languageCode),
          ).copyWith(
            color: AppColors.text,
            fontFamily: family,
            fontFamilyFallback: base.textTheme.titleLarge?.fontFamilyFallback,
          ),
    ),
    cardTheme: CardThemeData(
      color: AppColors.surface,
      surfaceTintColor: Colors.transparent,
      elevation: 2,
      shadowColor: const Color(0x40000000),
      // One gap between cards everywhere (M16 polish), and cards line up
      // with the rest of the screen at the sides.
      margin: const EdgeInsets.only(bottom: AppSpace.cardGap),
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
