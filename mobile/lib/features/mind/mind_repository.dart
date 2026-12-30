import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_client.dart';
import '../../core/api/api_error.dart';
import '../auth/auth_controller.dart';

/// The four games, as the server names them (M13, ADR-039).
enum MindGame {
  shoppingList('shopping_list'),
  pairs('pairs'),
  money('money'),
  calendar('calendar');

  const MindGame(this.apiName);
  final String apiName;

  /// Pairs and the calendar are practice only: no count is sent (D3).
  bool get counted => this == shoppingList || this == money;
}

/// Today's state: which games are already done (no score ever comes back).
class MindToday {
  const MindToday({required this.date, required this.done});

  factory MindToday.fromJson(Map<String, dynamic> json) => MindToday(
    date: DateTime.parse(json['date'] as String),
    done: {
      for (final g in json['done_games'] as List)
        for (final game in MindGame.values)
          if (game.apiName == g) game,
    },
  );

  /// The patient's own day (their time zone).
  final DateTime date;
  final Set<MindGame> done;

  bool get allDone => done.length == MindGame.values.length;
}

class MindRepository {
  MindRepository(this._dio);

  final Dio _dio;

  Future<MindToday> today() => callApi(() async {
    final r = await _dio.get<Map<String, dynamic>>('/me/mind-exercises');
    return MindToday.fromJson(r.data!);
  });

  /// Saves one finished game. [correct] only for the counted games.
  Future<void> save(MindGame game, {int? correct}) => callApi(() async {
    await _dio.post<Map<String, dynamic>>(
      '/me/mind-exercises',
      data: {'game': game.apiName, if (game.counted) 'correct': correct},
    );
  });
}

final mindRepositoryProvider = Provider<MindRepository>(
  (ref) => MindRepository(ref.watch(dioProvider)),
);

final mindTodayProvider = FutureProvider.autoDispose<MindToday>((ref) {
  if (ref.watch(authControllerProvider) is! SignedIn) {
    throw const ApiError('not_authenticated');
  }
  return ref.watch(mindRepositoryProvider).today();
}, retry: (_, _) => null);

/// The phone's date and time, for the calendar game. Tests fix it.
final mindClockProvider = Provider<DateTime Function()>((ref) => DateTime.now);
