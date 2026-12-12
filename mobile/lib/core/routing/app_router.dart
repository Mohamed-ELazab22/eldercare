import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../features/health/health_screen.dart';

/// App routes. Role-based routes (patient, doctor, physiotherapist) are added in M1.
final routerProvider = Provider<GoRouter>((ref) {
  return GoRouter(
    routes: [
      GoRoute(
        path: '/',
        name: 'home',
        builder: (context, state) => const HealthScreen(),
      ),
    ],
  );
});
