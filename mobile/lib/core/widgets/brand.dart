import 'package:material_ui/material_ui.dart';

import '../theme/app_colors.dart';

/// The ElderCare mark (a caring hand around a heart) on a white rounded
/// square, as in the design system. Decorative: screen readers skip it, the
/// app name next to it is read instead.
class BrandMark extends StatelessWidget {
  const BrandMark({super.key, this.size = 64});

  /// Width and height of the white square.
  final double size;

  @override
  Widget build(BuildContext context) => ExcludeSemantics(
    child: Container(
      key: const Key('brand-mark'),
      width: size,
      height: size,
      padding: EdgeInsets.all(size * 0.125),
      decoration: BoxDecoration(
        color: AppColors.surface,
        borderRadius: BorderRadius.circular(size / 4),
      ),
      child: Image.asset('assets/brand/logo.png', fit: BoxFit.contain),
    ),
  );
}

/// The mark and the name "ElderCare" side by side.
class BrandHeader extends StatelessWidget {
  const BrandHeader({super.key, this.size = 64, this.onLongPress});

  final double size;

  /// Optional hidden action on the name (the server status, PR #37).
  final VoidCallback? onLongPress;

  @override
  Widget build(BuildContext context) {
    final name = Text(
      'ElderCare',
      style: TextStyle(
        // The name is a brand: always Inter, in both languages.
        fontFamily: 'Inter',
        fontWeight: FontWeight.bold,
        fontSize: size * 0.44,
        color: AppColors.primary,
      ),
    );
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        BrandMark(size: size),
        const SizedBox(width: 12),
        Flexible(
          child: onLongPress == null
              ? name
              // Hidden from screen readers too, so it is not announced.
              : GestureDetector(
                  key: const Key('app-title'),
                  excludeFromSemantics: true,
                  onLongPress: onLongPress,
                  child: name,
                ),
        ),
      ],
    );
  }
}
