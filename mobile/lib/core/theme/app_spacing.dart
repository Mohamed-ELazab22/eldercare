import 'package:material_ui/material_ui.dart';

/// The spacing scale (M16 polish): 4, 8, 12, 16, 20, 24. Every padding and
/// gap in the app is one of these steps.
abstract final class AppSpace {
  static const xs = 4.0;
  static const s = 8.0;
  static const m = 12.0;
  static const l = 16.0;
  static const xl = 20.0;
  static const xxl = 24.0;

  /// The gap between two cards in a list.
  static const cardGap = m;

  /// Around the content of every screen (Figma: screen padding 20).
  static const screen = EdgeInsets.all(xl);

  /// Inside every card.
  static const card = EdgeInsets.all(l);

  /// [screen] with room at the bottom for a floating button.
  static const screenAboveFab = EdgeInsets.fromLTRB(xl, xl, xl, 96);
}
