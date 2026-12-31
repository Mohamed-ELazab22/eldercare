import 'package:material_ui/material_ui.dart';

/// The 13 colour tokens of the M16 design system (Figma "Design system" page,
/// `07_UI_UX_Design.md`). Every colour in the app comes from here.
///
/// Contrast (WCAG AA, 4.5:1 for text) is checked in
/// `test/core/theme_contrast_test.dart`, including text over the main
/// screens' gradient. One rule follows from it: [accent] is never used for
/// text, and never behind white text (2.95:1); it is for decoration only,
/// such as Noor's ring.
///
/// The final pass (2026-12-31) made [background] darker so white cards stand
/// out, and [muted] darker so it keeps AA on it (5.2:1). The darker [muted]
/// also passes on [soft] (5.19:1), so the earlier rule "never muted on soft"
/// is no longer needed.
abstract final class AppColors {
  /// Buttons, headers, links.
  static const primary = Color(0xFF0F5E63);

  /// Highlights and Noor's ring. Decoration only (see above).
  static const accent = Color(0xFFE07A5F);

  /// Chips, quiet cards, the selected navigation item.
  static const soft = Color(0xFFDCEBEA);

  /// The app background.
  static const background = Color(0xFFF0E7DA);

  /// Top of the main screens' gradient: it fades into [background] by a
  /// third of the screen height (see `MainBackground`).
  static const backgroundTop = Color(0xFFE3EDE8);

  /// Cards, inputs, and text on [primary].
  static const surface = Color(0xFFFFFFFF);

  /// Body text.
  static const text = Color(0xFF1E2B2C);

  /// Secondary text. Elderly mode shows it as [text].
  static const muted = Color(0xFF55625F);

  // Status colours: always shown together with an icon and a word, never alone.

  /// Taken, success.
  static const ok = Color(0xFF2A7230);

  /// Moderate level, warnings.
  static const warning = Color(0xFF7A5300);

  /// Background of a [warning] chip or box.
  static const warningBg = Color(0xFFFFF1D6);

  /// Overdue, Major, errors.
  static const alert = Color(0xFF9A3D24);

  /// Background of an [alert] chip or box.
  static const alertBg = Color(0xFFFBE9E3);
}
