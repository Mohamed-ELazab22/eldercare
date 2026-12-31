import 'dart:math' as math;

import 'package:eldercare/core/theme/app_colors.dart';
import 'package:eldercare/core/theme/app_theme.dart';
import 'package:eldercare/core/widgets/main_background.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

/// WCAG 2.x relative luminance of an opaque colour.
double _luminance(Color c) {
  double channel(double v) =>
      v <= 0.04045 ? v / 12.92 : math.pow((v + 0.055) / 1.055, 2.4).toDouble();
  return 0.2126 * channel(c.r) + 0.7152 * channel(c.g) + 0.0722 * channel(c.b);
}

/// WCAG contrast ratio, from 1 to 21.
double contrast(Color a, Color b) {
  final la = _luminance(a), lb = _luminance(b);
  final hi = math.max(la, lb), lo = math.min(la, lb);
  return (hi + 0.05) / (lo + 0.05);
}

/// Every text-on-background pair the M16 design uses for normal-size text.
/// AA needs 4.5:1.
const textPairs = {
  'text on background': (AppColors.text, AppColors.background),
  'text on surface': (AppColors.text, AppColors.surface),
  'text on soft': (AppColors.text, AppColors.soft),
  'text on warningBg': (AppColors.text, AppColors.warningBg),
  'text on alertBg': (AppColors.text, AppColors.alertBg),
  'muted on background': (AppColors.muted, AppColors.background),
  'muted on surface': (AppColors.muted, AppColors.surface),
  'muted on soft': (AppColors.muted, AppColors.soft),
  'muted on warningBg': (AppColors.muted, AppColors.warningBg),
  'muted on alertBg': (AppColors.muted, AppColors.alertBg),
  'primary on background': (AppColors.primary, AppColors.background),
  'primary on surface': (AppColors.primary, AppColors.surface),
  'primary on soft': (AppColors.primary, AppColors.soft),
  'primary on alertBg': (AppColors.primary, AppColors.alertBg),
  'surface on primary': (AppColors.surface, AppColors.primary),
  'ok on background': (AppColors.ok, AppColors.background),
  'ok on surface': (AppColors.ok, AppColors.surface),
  'ok on soft': (AppColors.ok, AppColors.soft),
  'warning on background': (AppColors.warning, AppColors.background),
  'warning on surface': (AppColors.warning, AppColors.surface),
  'warning on warningBg': (AppColors.warning, AppColors.warningBg),
  'alert on background': (AppColors.alert, AppColors.background),
  'alert on surface': (AppColors.alert, AppColors.surface),
  'alert on alertBg': (AppColors.alert, AppColors.alertBg),
  'surface on alert': (AppColors.surface, AppColors.alert),
};

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('WCAG AA contrast of the colour tokens', () {
    for (final MapEntry(key: name, value: (fg, bg)) in textPairs.entries) {
      test(name, () {
        expect(contrast(fg, bg), greaterThanOrEqualTo(4.5), reason: name);
      });
    }

    test('the forbidden pair really fails, so the rule stays needed', () {
      // accent is decoration only.
      expect(contrast(AppColors.accent, AppColors.surface), lessThan(4.5));
      expect(contrast(AppColors.surface, AppColors.accent), lessThan(4.5));
    });

    test('the final-pass values: background #F0E7DA, muted 5.2:1 on it', () {
      expect(AppColors.background, const Color(0xFFF0E7DA));
      expect(AppColors.backgroundTop, const Color(0xFFE3EDE8));
      expect(AppColors.muted, const Color(0xFF55625F));
      expect(
        contrast(AppColors.muted, AppColors.background),
        closeTo(5.2, 0.05),
      );
    });

    test('every text colour passes AA over the main screens\' gradient', () {
      // The gradient blends backgroundTop into background by a third of the
      // screen; sample the blend and check every colour used for text on it.
      expect(mainBackgroundStop, closeTo(1 / 3, 0.01));
      for (var i = 0; i <= 20; i++) {
        final bg = Color.lerp(
          AppColors.backgroundTop,
          AppColors.background,
          i / 20,
        )!;
        for (final fg in [
          AppColors.text,
          AppColors.muted,
          AppColors.primary,
          AppColors.ok,
          AppColors.warning,
          AppColors.alert,
        ]) {
          expect(
            contrast(fg, bg),
            greaterThanOrEqualTo(4.5),
            reason: '$fg on $bg',
          );
        }
      }
    });
  });

  group('elderly mode', () {
    final theme = buildAppTheme(elderly: true);

    test('secondary text, hints and outlines become the text colour', () {
      expect(theme.colorScheme.onSurfaceVariant, AppColors.text);
      expect(theme.colorScheme.outline, AppColors.text);
      expect(theme.inputDecorationTheme.hintStyle?.color, AppColors.text);
      expect(theme.inputDecorationTheme.labelStyle?.color, AppColors.text);
    });

    test('its text colours pass AA on every background', () {
      for (final bg in [
        AppColors.background,
        AppColors.surface,
        AppColors.soft,
        AppColors.warningBg,
        AppColors.alertBg,
      ]) {
        expect(contrast(theme.colorScheme.onSurface, bg), greaterThan(4.5));
        expect(
          contrast(theme.colorScheme.onSurfaceVariant, bg),
          greaterThan(4.5),
        );
      }
    });

    test('touch targets stay at least 64 dp', () {
      expect(
        theme.filledButtonTheme.style?.minimumSize?.resolve({}),
        const Size(elderlyTarget, elderlyTarget),
      );
    });
  });

  group('fonts (M16)', () {
    test('Arabic uses Cairo, English uses Inter with Cairo as fallback', () {
      final ar = buildAppTheme(languageCode: 'ar');
      final en = buildAppTheme(languageCode: 'en');
      expect(ar.textTheme.bodyMedium?.fontFamily, 'Cairo');
      expect(en.textTheme.bodyMedium?.fontFamily, 'Inter');
      expect(en.textTheme.bodyMedium?.fontFamilyFallback, contains('Cairo'));
      expect(fontFamilyFor('en'), englishFontFamily);
      expect(fontFamilyFor('ar'), appFontFamily);
    });

    test('Inter font files and their licence are bundled as assets', () async {
      for (final file in [
        'Inter-Regular.ttf',
        'Inter-SemiBold.ttf',
        'Inter-Bold.ttf',
      ]) {
        final data = await rootBundle.load('assets/fonts/inter/$file');
        expect(data.lengthInBytes, greaterThan(100000), reason: file);
      }
      final licence = await rootBundle.loadString('assets/fonts/inter/OFL.txt');
      expect(licence, contains('SIL Open Font License, Version 1.1'));
    });

    test('the brand images are bundled', () async {
      for (final file in ['logo.png', 'noor.png']) {
        final data = await rootBundle.load('assets/brand/$file');
        expect(data.lengthInBytes, greaterThan(1000), reason: file);
      }
    });
  });
}
