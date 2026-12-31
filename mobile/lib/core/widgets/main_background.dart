import 'package:material_ui/material_ui.dart';

import '../theme/app_colors.dart';

/// Where the gradient of [MainBackground] reaches the flat background: about
/// a third of the screen height.
const mainBackgroundStop = 0.33;

/// The light gradient behind the main screens (the bottom bar's tabs): from
/// [AppColors.backgroundTop] at the top into [AppColors.background] by a third
/// of the screen, then flat. It sits behind the content only: the screen's
/// Scaffold and app bar are made transparent so it shows through, while cards
/// keep their own solid white.
///
/// The gradient is painted inside the page, so page transitions stay opaque.
class MainBackground extends StatelessWidget {
  const MainBackground({super.key, required this.child});

  /// The screen's Scaffold.
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return DecoratedBox(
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
      child: Theme(
        data: theme.copyWith(
          scaffoldBackgroundColor: Colors.transparent,
          appBarTheme: theme.appBarTheme.copyWith(
            backgroundColor: Colors.transparent,
          ),
        ),
        child: child,
      ),
    );
  }
}
