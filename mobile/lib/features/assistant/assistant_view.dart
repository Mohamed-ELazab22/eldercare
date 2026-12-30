import '../../core/auth/session.dart';

import '../../core/theme/app_colors.dart';
import '../../core/time/clock.dart';

import '../../l10n/app_localizations.dart';
import '../auth/auth_controller.dart';
import '../medications/medications_models.dart';
import '../medications/today_provider.dart';
import '../notifications/notifications_repository.dart';
import '../profile/patient_gender.dart';
import '../profile/profile_repository.dart';
import '../rehab/rehab_models.dart';
import '../rehab/rehab_repository.dart';
import 'assistant_controller.dart';
import 'assistant_settings.dart';

import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

/// How long before an exercise the assistant mentions it (M12 decision 3).
const exerciseHeadsUp = Duration(minutes: 15);

/// The assistant at the top of the patient's Home (M12, ADR-038): a small
/// shape and a speech bubble. It notices four events while Home is open and
/// hands each to [AssistantController], which says it once:
/// - a dose is due now;
/// - a dose is overdue (never "you forgot" or "you missed": it is past its
///   time, and the patient should ask the doctor before taking it);
/// - the doctor sent new instructions (never their content);
/// - an exercise starts within 15 minutes.
///
/// Without "Say names aloud" it only says "your medicine" / "your
/// exercises".
class AssistantView extends ConsumerStatefulWidget {
  const AssistantView({super.key});

  /// How often the time-based events are checked.
  static const checkEvery = Duration(minutes: 1);

  @override
  ConsumerState<AssistantView> createState() => _AssistantViewState();
}

class _AssistantViewState extends ConsumerState<AssistantView> {
  Timer? _ticker;
  AppLifecycleListener? _lifecycle;
  final _subscriptions = <ProviderSubscription<Object?>>[];
  List<UpcomingExercise> _exercises = const [];
  var _checkingInstructions = false;

  @override
  void initState() {
    super.initState();
    _ticker = Timer.periodic(AssistantView.checkEvery, (_) => _check());
    _lifecycle = AppLifecycleListener(onResume: _loadExercises);
    _subscriptions
      ..add(ref.listenManual(todayOccurrencesProvider, (_, _) => _check()))
      ..add(
        ref.listenManual<AsyncValue<int>>(unreadCountProvider, (_, next) {
          if ((next.value ?? 0) > 0) unawaited(_checkInstructions());
        }, fireImmediately: true),
      );
    WidgetsBinding.instance.addPostFrameCallback((_) {
      _check();
      _loadExercises();
    });
  }

  @override
  void dispose() {
    _ticker?.cancel();
    _lifecycle?.dispose();
    for (final s in _subscriptions) {
      s.close();
    }
    super.dispose();
  }

  bool get _sayNames => ref.read(assistantSettingsProvider).sayNames;

  void _announce(String id, String text) {
    final l10n = AppLocalizations.of(context);
    ref
        .read(assistantProvider.notifier)
        .announce(
          AssistantMessage(id: id, text: text, languageCode: l10n.localeName),
        );
  }

  String _names(Iterable<String> names) =>
      names.toSet().join(AppLocalizations.of(context).assistantNamesJoin);

  String _doseName(Occurrence o) =>
      AppLocalizations.of(context).localeName == 'ar'
      ? (o.medicationNameAr ?? o.medicationName)
      : o.medicationName;

  /// Exercise times in the next few hours (refreshed on resume).
  Future<void> _loadExercises() async {
    final now = ref.read(clockProvider)().toUtc();
    try {
      final list = await ref
          .read(rehabRepositoryProvider)
          .myExerciseOccurrences(now, now.add(const Duration(hours: 6)));
      if (!mounted) return;
      _exercises = list;
      _check();
    } catch (_) {
      // No exercise heads-up this time; reminders still come.
    }
  }

  /// New instructions: an unread "instruction delivered" or "instruction
  /// updated" notification.
  Future<void> _checkInstructions() async {
    if (_checkingInstructions) return;
    _checkingInstructions = true;
    try {
      final page = await ref.read(notificationsRepositoryProvider).list();
      if (!mounted) return;
      final newest = page.items
          .where(
            (n) =>
                !n.isRead &&
                (n.type == 'instruction_delivered' ||
                    n.type == 'instruction_updated'),
          )
          .firstOrNull;
      if (newest != null) {
        _announce(
          'instruction:${newest.id}',
          AppLocalizations.of(context).assistantNewInstructions,
        );
      }
    } catch (_) {
      // Checked again with the next poll.
    } finally {
      _checkingInstructions = false;
    }
  }

  void _check() {
    if (!mounted) return;
    final l10n = AppLocalizations.of(context);
    final now = ref.read(clockProvider)();
    final names = _sayNames;

    final today = ref.read(todayOccurrencesProvider).value;
    if (today != null) {
      final groups = groupToday(today.items, now);
      // Due now: its time has come and it can be answered.
      final due = groups.now.where((o) => !o.scheduledAt.isAfter(now));
      final times = {for (final o in due) o.scheduledAt}.toList()..sort();
      for (final at in times) {
        final doses = due.where((o) => o.scheduledAt == at);
        _announce(
          'due:${at.toUtc().toIso8601String()}',
          names
              ? l10n.assistantDoseDueNamed(_names(doses.map(_doseName)))
              : l10n.assistantDoseDue,
        );
      }
      final overdue = groups.overdue;
      if (overdue.isNotEmpty) {
        final many = overdue.length > 1;
        final list = _names(overdue.map(_doseName));
        // «اسأل / اسألي دكتورك»: the profile's gender, masculine when empty.
        final gender = genderOf(ref.read(myProfileProvider).value);
        _announce('overdue:${overdue.map((o) => o.key).join(',')}', switch ((
          names,
          many,
        )) {
          (false, false) => l10n.assistantOverdue(gender),
          (false, true) => l10n.assistantOverdueMany(gender),
          (true, false) => l10n.assistantOverdueNamed(list, gender),
          (true, true) => l10n.assistantOverdueNamedMany(list, gender),
        });
      }
    }

    final soon = _exercises.where(
      (e) =>
          e.status == 'due' &&
          e.scheduledAt.isAfter(now) &&
          !e.scheduledAt.isAfter(now.add(exerciseHeadsUp)),
    );
    final times = {for (final e in soon) e.scheduledAt}.toList()..sort();
    for (final at in times) {
      final exercises = soon.where((e) => e.scheduledAt == at);
      _announce(
        'exercise:${at.toUtc().toIso8601String()}',
        names
            ? l10n.assistantExerciseSoonNamed(
                _names(exercises.map((e) => e.name)),
              )
            : l10n.assistantExerciseSoon,
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final auth = ref.watch(authControllerProvider);
    if (auth is! SignedIn || auth.user.role != UserRole.patient) {
      return const SizedBox.shrink();
    }
    final state = ref.watch(assistantProvider);
    final message = state.message;
    final note = switch (state) {
      AssistantState(noVoice: true, :final message?) =>
        message.languageCode == 'ar'
            ? l10n.assistantNoArabicVoice
            : l10n.assistantNoEnglishVoice,
      AssistantState(failed: true) => l10n.assistantSpeechFailed,
      _ => null,
    };
    final theme = Theme.of(context);

    return Padding(
      padding: const EdgeInsets.only(bottom: 16),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          AssistantAvatar(speaking: state.speaking),
          const SizedBox(width: 12),
          Expanded(
            child: Semantics(
              liveRegion: true,
              button: message != null,
              hint: message != null ? l10n.assistantRepeat : null,
              child: Material(
                key: const Key('assistant-bubble'),
                color: AppColors.softSage,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(16),
                  side: const BorderSide(color: AppColors.forestGreen),
                ),
                child: InkWell(
                  borderRadius: BorderRadius.circular(16),
                  onTap: message == null
                      ? null
                      : () => ref.read(assistantProvider.notifier).repeat(),
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(minHeight: 56),
                    child: Padding(
                      padding: const EdgeInsets.all(12),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            message?.text ?? l10n.assistantIdle,
                            key: const Key('assistant-text'),
                            style: theme.textTheme.bodyLarge?.copyWith(
                              color: AppColors.darkText,
                            ),
                          ),
                          if (note != null) ...[
                            const SizedBox(height: 8),
                            Text(
                              note,
                              key: const Key('assistant-note'),
                              style: theme.textTheme.bodyMedium?.copyWith(
                                color: AppColors.darkText,
                              ),
                            ),
                          ],
                        ],
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// The assistant's look: a soft circle that "breathes" while speaking. The
/// final character comes later (M16) and replaces only this widget.
class AssistantAvatar extends StatefulWidget {
  const AssistantAvatar({super.key, required this.speaking});
  final bool speaking;

  @override
  State<AssistantAvatar> createState() => _AssistantAvatarState();
}

class _AssistantAvatarState extends State<AssistantAvatar>
    with SingleTickerProviderStateMixin {
  late final _pulse = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 900),
    lowerBound: 0.92,
    upperBound: 1.08,
    value: 1,
  );

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _update();
  }

  @override
  void didUpdateWidget(AssistantAvatar oldWidget) {
    super.didUpdateWidget(oldWidget);
    _update();
  }

  void _update() {
    final still = MediaQuery.disableAnimationsOf(context);
    if (widget.speaking && !still) {
      if (!_pulse.isAnimating) _pulse.repeat(reverse: true);
    } else {
      _pulse
        ..stop()
        ..value = 1;
    }
  }

  @override
  void dispose() {
    _pulse.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ExcludeSemantics(
    child: ScaleTransition(
      scale: _pulse,
      child: Container(
        key: const Key('assistant-avatar'),
        width: 56,
        height: 56,
        decoration: const BoxDecoration(
          shape: BoxShape.circle,
          gradient: RadialGradient(
            colors: [AppColors.softSage, AppColors.forestGreen],
          ),
        ),
        child: const Icon(
          Icons.record_voice_over_outlined,
          color: AppColors.white,
        ),
      ),
    ),
  );
}
