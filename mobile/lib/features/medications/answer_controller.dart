import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart' show AppLifecycleListener;
import 'package:uuid/uuid.dart';

import '../../core/api/api_error.dart';
import '../auth/auth_controller.dart';
import 'medications_models.dart';
import 'local_reminders.dart';
import 'medications_repository.dart';
import 'reminder_planner.dart';
import 'reminder_sync.dart';
import 'today_provider.dart';

/// How long the app waits before sending an answer, so the patient can tap
/// Undo (M4 plan addition). The server rule stays the same: once sent, an
/// answer is final (BR-017).
const undoPeriod = Duration(seconds: 5);

enum PendingStage {
  /// Waiting [undoPeriod]; Undo is still possible.
  waiting,

  /// Sent, no reply yet.
  sending,

  /// The server saved it; shown until the list reloads with the answer.
  saved,

  /// Not saved (no network, outside the window, ...); can be sent again.
  failed,
}

/// An answer the app has not finished sending.
class PendingAnswer {
  const PendingAnswer({
    required this.occurrence,
    required this.response,
    required this.operationId,
    required this.stage,
    this.error,
  });

  final Occurrence occurrence;
  final AnswerResponse response;

  /// Made once, when the patient taps, and reused on every retry, so the
  /// server never saves two answers for one tap (FR-034).
  final String operationId;
  final PendingStage stage;
  final ApiError? error;

  PendingAnswer copyWith({required PendingStage stage, ApiError? error}) =>
      PendingAnswer(
        occurrence: occurrence,
        response: response,
        operationId: operationId,
        stage: stage,
        error: error,
      );
}

/// Answers being sent, by occurrence key. Lives as long as the session, so
/// a pending answer survives leaving the Home screen.
///
/// - [answer] starts the Undo period; [undo] cancels it before anything is
///   sent.
/// - When the app goes to the background (Home button, switching apps,
///   swiping it away), waiting answers are sent at once.
/// - If Android kills the app during the Undo period, the answer is not sent:
///   the dose stays unanswered (Due, later Not Recorded) and is never
///   recorded wrongly. Pending answers are never stored on the phone.
class AnswerController extends Notifier<Map<String, PendingAnswer>> {
  final _timers = <String, Timer>{};

  @override
  Map<String, PendingAnswer> build() {
    // A new session (or logout) starts empty; timers of the old one stop.
    ref.watch(authControllerProvider);
    final lifecycle = AppLifecycleListener(onHide: sendWaitingNow);
    ref.onDispose(() {
      lifecycle.dispose();
      for (final timer in _timers.values) {
        timer.cancel();
      }
      _timers.clear();
    });
    return const {};
  }

  void _put(String key, PendingAnswer? value) {
    final next = {...state};
    if (value == null) {
      next.remove(key);
    } else {
      next[key] = value;
    }
    state = next;
  }

  /// Taken or Skipped was tapped. Ignored if this dose already has an answer
  /// on its way (a double tap sends one answer).
  void answer(Occurrence occurrence, AnswerResponse response) {
    final key = occurrence.key;
    if (state.containsKey(key)) return;
    _put(
      key,
      PendingAnswer(
        occurrence: occurrence,
        response: response,
        operationId: const Uuid().v4(),
        stage: PendingStage.waiting,
      ),
    );
    _timers[key] = Timer(undoPeriod, () => _send(key));
  }

  /// Cancels a waiting answer; nothing was sent.
  void undo(String key) {
    if (state[key]?.stage != PendingStage.waiting) return;
    _timers.remove(key)?.cancel();
    _put(key, null);
  }

  /// Sends a failed answer again, with the same operation id.
  Future<void> retry(String key) async {
    if (state[key]?.stage != PendingStage.failed) return;
    await _send(key);
  }

  /// Sends every waiting answer now (the app is going to the background).
  void sendWaitingNow() {
    for (final entry in state.entries.toList()) {
      if (entry.value.stage == PendingStage.waiting) {
        unawaited(_send(entry.key));
      }
    }
  }

  /// Forgets saved answers once the reloaded list shows them.
  void forgetSaved() {
    final next = {
      for (final e in state.entries)
        if (e.value.stage != PendingStage.saved) e.key: e.value,
    };
    if (next.length != state.length) state = next;
  }

  Future<void> _send(String key) async {
    _timers.remove(key)?.cancel();
    final pending = state[key];
    if (pending == null || pending.stage == PendingStage.sending) return;
    _put(key, pending.copyWith(stage: PendingStage.sending));
    try {
      await ref
          .read(medicationsRepositoryProvider)
          .recordAnswer(
            pending.occurrence,
            pending.response,
            clientOperationId: pending.operationId,
          );
      if (!ref.mounted) return;
      _put(key, pending.copyWith(stage: PendingStage.saved));
      ref.invalidate(todayOccurrencesProvider);
      // The answered dose needs no reminder any more (also not a "Remind
      // me later" one).
      unawaited(ref.read(localRemindersProvider).cancel(remindLaterId(key)));
      unawaited(ref.read(reminderSyncProvider.notifier).sync());
    } on ApiError catch (e) {
      if (!ref.mounted) return;
      if (e.code == 'already_answered') {
        // Answered elsewhere (or an earlier try got through): show the
        // server's answer.
        _put(key, null);
        ref.invalidate(todayOccurrencesProvider);
        return;
      }
      _put(key, pending.copyWith(stage: PendingStage.failed, error: e));
    }
  }
}

final answerControllerProvider =
    NotifierProvider<AnswerController, Map<String, PendingAnswer>>(
      AnswerController.new,
    );
