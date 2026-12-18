import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/auth/session.dart';
import '../../core/time/clock.dart';
import '../auth/auth_controller.dart';
import 'local_reminders.dart';
import 'medications_models.dart';
import 'today_provider.dart';

/// The dose whose notification the patient tapped (its occurrence key), or
/// null. Home shows it at the top as "Medication due now", because the
/// notification itself only says "Time for your medication" and several
/// doses can be open at once.
///
/// Set by a tap while the app runs, or by the tap that started the app.
/// Cleared when the patient closes the card or signs out.
class FocusedDose extends Notifier<String?> {
  @override
  String? build() {
    final auth = ref.watch(authControllerProvider);
    if (auth is! SignedIn || auth.user.role != UserRole.patient) return null;

    final local = ref.watch(localRemindersProvider);
    final taps = local.taps.listen((key) {
      if (key != null) state = key;
    });
    ref.onDispose(taps.cancel);
    unawaited(
      local.launchPayload().then((key) {
        if (key != null && ref.mounted) state = key;
      }),
    );
    return null;
  }

  void clear() => state = null;
}

final focusedDoseProvider = NotifierProvider<FocusedDose, String?>(
  FocusedDose.new,
);

/// The doses for the "Medication due now" card: the tapped dose and any other
/// dose at exactly the same time, if they can still be answered. Empty when
/// nothing was tapped, or the tapped dose was answered meanwhile or no longer
/// exists; Home then looks as usual.
final askedNowProvider = Provider.autoDispose<List<Occurrence>>((ref) {
  final key = ref.watch(focusedDoseProvider);
  final list = ref.watch(todayOccurrencesProvider).value;
  if (key == null || list == null) return const [];
  final now = ref.watch(clockProvider)();
  final tapped = list.items.where((o) => o.key == key).firstOrNull;
  if (tapped == null || !tapped.canAnswerAt(now)) return const [];
  return [
    for (final o in list.items)
      if (o.scheduledAt == tapped.scheduledAt && o.canAnswerAt(now)) o,
  ];
});
