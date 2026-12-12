import 'package:material_ui/material_ui.dart';

/// Visual tokens from the UI/UX guide (07_UI_UX_Design.md).
abstract final class AppColors {
  static const forestGreen = Color(0xFF244C43); // Deep Forest Green
  static const softSage = Color(0xFFE8EFEA);
  static const warmSand = Color(0xFFF5F0E6);
  static const white = Color(0xFFFFFFFF);
  static const darkText = Color(0xFF25312D);

  // Status colours: always shown together with an icon and a word, never alone.
  static const statusOk = Color(0xFF2E7D32);
  static const statusWarning = Color(0xFF9A6700);
  static const statusError = Color(0xFFB3261E);
}
