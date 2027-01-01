import 'package:material_ui/material_ui.dart';

import '../theme/app_colors.dart';

/// Where the gradient of [MainBackground] reaches the flat background: a
/// third of the screen height.
const mainBackgroundStop = 0.33;

/// The app's background (Figma, final colour pass): a vertical gradient from
/// [AppColors.backgroundTop] at the top into [AppColors.background] by a third
/// of the screen, then flat cream.
///
/// It is not added screen by screen. [BackgroundPageTransitionsBuilder] puts
/// it behind every page of the app (all three roles, signed in or out), and
/// the theme makes Scaffolds and app bars transparent so it shows behind the
/// title; cards keep their own solid white and the bottom bar its own colour.
/// It sits behind the page's content, not inside its scroll view, so it stays
/// still while the content scrolls.
class MainBackground extends StatelessWidget {
  const MainBackground({super.key, required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) => DecoratedBox(
    key: const Key('main-background'),
    decoration: const BoxDecoration(
      gradient: LinearGradient(
        begin: Alignment.topCenter,
        end: Alignment.bottomCenter,
        colors: [
          AppColors.backgroundTop,
          AppColors.background,
          AppColors.background,
        ],
        stops: [0, mainBackgroundStop, 1],
      ),
    ),
    child: child,
  );
}

/// Wraps every page in [MainBackground], then animates it as [inner] does.
/// The gradient is painted inside each page, so a page is opaque during its
/// transition and the page underneath never shows through.
class BackgroundPageTransitionsBuilder extends PageTransitionsBuilder {
  const BackgroundPageTransitionsBuilder(this.inner);

  final PageTransitionsBuilder inner;

  @override
  Widget buildTransitions<T>(
    PageRoute<T> route,
    BuildContext context,
    Animation<double> animation,
    Animation<double> secondaryAnimation,
    Widget child,
  ) => inner.buildTransitions(
    route,
    context,
    animation,
    secondaryAnimation,
    MainBackground(child: child),
  );
}
