import '../../core/auth/session.dart';

import '../../core/theme/app_colors.dart';
import '../../core/theme/app_spacing.dart';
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
import 'elderly_home.dart' show firstLaunchQuestionsDoneProvider;

import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

/// How soon an exercise must start to be called "coming up soon"; later
/// ones today are "later today" (M12 decision 3).
const exerciseHeadsUp = Duration(minutes: 15);

/// How far ahead exercises are looked up for today's summary.
const exerciseLookAhead = Duration(hours: 12);

/// Noor at the top of the patient's Home (M12, ADR-038; named in M16).
///
/// Phone test of 2027-01-01: she never speaks on her own, except for her
/// one-time introduction on the first sign-in on this phone. Her ring pulses
/// gently and a line under her invites a tap. A tap says the most important
/// thing of today, in this order:
/// 1. doses past their time (never "you forgot" or "you missed": ask the
///    doctor before taking it);
/// 2. doses due now;
/// 3. new instructions from the doctor (never their content);
/// 4. exercises coming up today.
/// With more than one thing, only the first is said and "And X more things"
/// is shown; each further tap says the next one, then it starts again. A tap
/// while she speaks stops her.
///
/// Without "Say names aloud" she only says "your medicine" / "your
/// exercises".
class AssistantView extends ConsumerStatefulWidget {
  const AssistantView({super.key});

  /// How often the ring pulses again while she waits for a tap.
  static const checkEvery = Duration(minutes: 1);

  @override
  ConsumerState<AssistantView> createState() => _AssistantViewState();
}

class _AssistantViewState extends ConsumerState<AssistantView> {
  Timer? _ticker;
  AppLifecycleListener? _lifecycle;
  final _subscriptions = <ProviderSubscription<Object?>>[];
  List<UpcomingExercise> _exercises = const [];
  var _newInstructions = false;
  var _checkingInstructions = false;

  /// The summary item said last (its index) and how many there were, for
  /// "And X more things"; null before the first tap.
  ({int index, int count})? _shown;

  /// Bumped to make the ring pulse again.
  var _pulse = 0;

  @override
  void initState() {
    super.initState();
    _ticker = Timer.periodic(AssistantView.checkEvery, (_) {
      if (!mounted) return;
      if (!ref.read(assistantProvider).speaking) setState(() => _pulse++);
      _introduceOnce();
    });
    _lifecycle = AppLifecycleListener(onResume: _loadExercises);
    _subscriptions.add(
      ref.listenManual<AsyncValue<int>>(unreadCountProvider, (_, next) {
        if ((next.value ?? 0) > 0) {
          unawaited(_checkInstructions());
        } else if (next.hasValue && _newInstructions) {
          setState(() => _newInstructions = false);
        }
      }, fireImmediately: true),
    );
    // Her introduction waits until the first-launch questions are answered
    // or dismissed: she never speaks while a question is on screen.
    _subscriptions.add(
      ref.listenManual<bool>(firstLaunchQuestionsDoneProvider, (_, done) {
        if (done) {
          WidgetsBinding.instance.addPostFrameCallback((_) => _introduceOnce());
        }
      }, fireImmediately: true),
    );
    WidgetsBinding.instance.addPostFrameCallback((_) => _loadExercises());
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

  /// Her one-time introduction (M16, D1): shown, and said with her voice
  /// on, the first time a patient's Home opens on this phone, even with
  /// nothing to say about the day. The only time she speaks untapped, and
  /// only once the first-launch questions are done and no dialog or other
  /// screen covers Home (otherwise she tries again at the next minute tick).
  void _introduceOnce() {
    if (!mounted || !ref.read(firstLaunchQuestionsDoneProvider)) return;
    if (!(ModalRoute.of(context)?.isCurrent ?? true)) return;
    final auth = ref.read(authControllerProvider);
    if (auth is! SignedIn || auth.user.role != UserRole.patient) return;
    final settings = ref.read(assistantSettingsProvider);
    if (settings.noorIntroduced) return;
    ref
        .read(assistantSettingsProvider.notifier)
        .update(settings.copyWith(noorIntroduced: true));
    final l10n = AppLocalizations.of(context);
    ref
        .read(assistantProvider.notifier)
        .announce(
          AssistantMessage(
            id: 'intro',
            text: l10n.assistantIntro,
            languageCode: l10n.localeName,
          ),
        );
  }

  String _names(Iterable<String> names) =>
      names.toSet().join(AppLocalizations.of(context).assistantNamesJoin);

  String _doseName(Occurrence o) =>
      AppLocalizations.of(context).localeName == 'ar'
      ? (o.medicationNameAr ?? o.medicationName)
      : o.medicationName;

  /// Exercise times in the next hours (loaded when Home opens and again
  /// when the app comes back to the foreground).
  Future<void> _loadExercises() async {
    final now = ref.read(clockProvider)().toUtc();
    try {
      final list = await ref
          .read(rehabRepositoryProvider)
          .myExerciseOccurrences(now, now.add(exerciseLookAhead));
      if (!mounted) return;
      setState(() => _exercises = list);
    } catch (_) {
      // No exercise in the summary this time; reminders still come.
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
      final any = page.items.any(
        (n) =>
            !n.isRead &&
            (n.type == 'instruction_delivered' ||
                n.type == 'instruction_updated'),
      );
      setState(() => _newInstructions = any);
    } catch (_) {
      // Checked again with the next poll.
    } finally {
      _checkingInstructions = false;
    }
  }

  /// Today's summary, most important first: one sentence per item.
  List<String> _items() {
    final l10n = AppLocalizations.of(context);
    final now = ref.read(clockProvider)();
    final names = _sayNames;
    final items = <String>[];

    final today = ref.read(todayOccurrencesProvider).value;
    if (today != null) {
      final groups = groupToday(today.items, now);
      final overdue = groups.overdue;
      if (overdue.isNotEmpty) {
        final many = overdue.length > 1;
        final list = _names(overdue.map(_doseName));
        // «اسأل / اسألي دكتورك»: the profile's gender, masculine when empty.
        final gender = genderOf(ref.read(myProfileProvider).value);
        items.add(switch ((names, many)) {
          (false, false) => l10n.assistantOverdue(gender),
          (false, true) => l10n.assistantOverdueMany(gender),
          (true, false) => l10n.assistantOverdueNamed(list, gender),
          (true, true) => l10n.assistantOverdueNamedMany(list, gender),
        });
      }
      // Due now: its time has come and it can be answered.
      final due = groups.now.where((o) => !o.scheduledAt.isAfter(now));
      if (due.isNotEmpty) {
        items.add(
          names
              ? l10n.assistantDoseDueNamed(_names(due.map(_doseName)))
              : l10n.assistantDoseDue,
        );
      }
    }

    if (_newInstructions) items.add(l10n.assistantNewInstructions);

    final ahead = _exercises
        .where((e) => e.status == 'due' && e.scheduledAt.isAfter(now))
        .toList();
    if (ahead.isNotEmpty) {
      final soon = ahead.any(
        (e) => !e.scheduledAt.isAfter(now.add(exerciseHeadsUp)),
      );
      final list = _names(ahead.map((e) => e.name));
      items.add(switch ((soon, names)) {
        (true, false) => l10n.assistantExerciseSoon,
        (true, true) => l10n.assistantExerciseSoonNamed(list),
        (false, false) => l10n.assistantExerciseLater,
        (false, true) => l10n.assistantExerciseLaterNamed(list),
      });
    }
    return items;
  }

  /// A tap: stops her while she speaks; otherwise says the next item.
  void _onTap() {
    final assistant = ref.read(assistantProvider.notifier);
    if (ref.read(assistantProvider).speaking) {
      unawaited(assistant.stop());
      return;
    }
    final l10n = AppLocalizations.of(context);
    final items = _items();
    final String text;
    if (items.isEmpty) {
      text = l10n.assistantNothingNow;
      setState(() => _shown = null);
    } else {
      final last = _shown;
      // After the last item (or if the list changed size), start again.
      final index = last == null || last.index + 1 >= items.length
          ? 0
          : last.index + 1;
      text = items[index];
      setState(() => _shown = (index: index, count: items.length));
    }
    unawaited(
      assistant.speakNow(
        AssistantMessage(
          id: 'summary',
          text: text,
          languageCode: l10n.localeName,
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final auth = ref.watch(authControllerProvider);
    if (auth is! SignedIn || auth.user.role != UserRole.patient) {
      return const SizedBox.shrink();
    }
    // Rebuilt when the doses change, so "And X more things" stays true.
    ref.watch(todayOccurrencesProvider);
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
    final elderly = ref.watch(
      assistantSettingsProvider.select((s) => s.elderlyMode),
    );

    // Under her sentence: "And X more things" after a summary item with
    // more to come; otherwise the invitation to tap.
    final shown = _shown;
    final more = message?.id == 'summary' && shown != null
        ? shown.count - shown.index - 1
        : 0;
    final String? secondLine;
    if (message == null) {
      secondLine = null;
    } else if (message.id == 'summary') {
      secondLine = more > 0 ? l10n.assistantMore(more) : null;
    } else {
      secondLine = l10n.assistantTapHint;
    }

    final words = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        // M16: her name above the sentence. Not read out: the sentence alone
        // is announced, as before.
        ExcludeSemantics(
          child: Text(
            l10n.assistantName,
            key: const Key('assistant-name'),
            style: theme.textTheme.labelLarge?.copyWith(
              color: AppColors.primary,
              fontWeight: FontWeight.bold,
            ),
          ),
        ),
        Text(
          message?.text ?? l10n.assistantTapHint,
          key: const Key('assistant-text'),
          style: theme.textTheme.bodyLarge?.copyWith(
            color: AppColors.text,
            fontWeight: FontWeight.w600,
          ),
        ),
        if (secondLine != null) ...[
          const SizedBox(height: 4),
          Text(
            secondLine,
            key: Key(more > 0 ? 'assistant-more' : 'assistant-hint'),
            style: theme.textTheme.bodyMedium?.copyWith(
              color: AppColors.primary,
              fontWeight: FontWeight.w600,
            ),
          ),
        ],
        if (note != null) ...[
          const SizedBox(height: 8),
          Text(
            note,
            key: const Key('assistant-note'),
            style: theme.textTheme.bodyMedium?.copyWith(color: AppColors.text),
          ),
        ],
      ],
    );

    // M16: one white card with Noor's picture and her words (Figma "Noor
    // bubble"). Always tappable.
    return Padding(
      padding: const EdgeInsets.only(bottom: 16),
      child: Semantics(
        liveRegion: true,
        button: true,
        hint: state.speaking ? l10n.assistantStopHint : l10n.assistantTapHint,
        child: Material(
          key: const Key('assistant-bubble'),
          color: AppColors.surface,
          elevation: 2,
          shadowColor: const Color(0x40000000),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(24),
            side: elderly
                ? const BorderSide(color: AppColors.text, width: 1.5)
                : BorderSide.none,
          ),
          child: InkWell(
            borderRadius: BorderRadius.circular(24),
            onTap: _onTap,
            child: ConstrainedBox(
              constraints: const BoxConstraints(minHeight: 56),
              child: Padding(
                padding: AppSpace.card,
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    AssistantAvatar(speaking: state.speaking, pulse: _pulse),
                    const SizedBox(width: 12),
                    Expanded(child: words),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Noor's look (M16): her picture in a circle with an accent ring.
/// - While she speaks the ring glows: a soft halo that grows and fades.
/// - While she waits for a tap, the ring pulses gently three times each
///   time [pulse] changes (on Home's first frame and once a minute), then
///   rests, so it invites a tap without moving all the time.
/// - With "reduce motion" nothing moves: a still halo while she speaks.
/// This is the only widget that draws her; a new picture is a new
/// `assets/brand/noor.png`.
class AssistantAvatar extends StatefulWidget {
  const AssistantAvatar({
    super.key,
    required this.speaking,
    this.pulse,
    this.size = 56,
  });
  final bool speaking;

  /// Changes to this start a gentle pulse (null: never pulses).
  final int? pulse;

  /// Diameter in dp (Figma draws 68; 56 keeps Home short at large text).
  final double size;

  @override
  State<AssistantAvatar> createState() => _AssistantAvatarState();
}

/// How many gentle pulses, and how long each takes.
const noorPulses = 3;
const noorPulseLength = Duration(milliseconds: 1400);

class _AssistantAvatarState extends State<AssistantAvatar>
    with TickerProviderStateMixin {
  late final _glow = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 900),
  );
  late final _idle = AnimationController(
    vsync: this,
    duration: noorPulseLength * noorPulses,
  );
  var _started = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _update();
    if (!_started) {
      _started = true;
      _startPulse();
    }
  }

  @override
  void didUpdateWidget(AssistantAvatar oldWidget) {
    super.didUpdateWidget(oldWidget);
    _update();
    if (widget.pulse != oldWidget.pulse) _startPulse();
  }

  bool get _still => MediaQuery.disableAnimationsOf(context);

  void _startPulse() {
    if (widget.pulse == null || widget.speaking || _still) return;
    _idle.forward(from: 0);
  }

  void _update() {
    if (widget.speaking) _idle.stop();
    if (widget.speaking && !_still) {
      if (!_glow.isAnimating) _glow.repeat(reverse: true);
    } else {
      _glow
        ..stop()
        ..value = widget.speaking ? 1 : 0;
    }
  }

  @override
  void dispose() {
    _glow.dispose();
    _idle.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ExcludeSemantics(
    child: AnimatedBuilder(
      animation: Listenable.merge([_glow, _idle]),
      builder: (context, child) {
        final t = _glow.value;
        // 0 → 1 → 0 once per pulse, 0 when resting.
        final p = _idle.isAnimating
            ? (1 - (2 * ((_idle.value * noorPulses) % 1) - 1).abs())
            : 0.0;
        return Container(
          key: const Key('assistant-avatar'),
          width: widget.size,
          height: widget.size,
          decoration: BoxDecoration(
            shape: BoxShape.circle,
            color: AppColors.soft,
            border: Border.all(
              color: AppColors.accent,
              width: widget.speaking ? 4 : 3,
            ),
            boxShadow: [
              if (widget.speaking)
                BoxShadow(
                  color: AppColors.accent.withValues(alpha: 0.25 + 0.3 * t),
                  blurRadius: 6 + 10 * t,
                  spreadRadius: 1 + 4 * t,
                )
              else if (p > 0)
                BoxShadow(
                  color: AppColors.accent.withValues(alpha: 0.35 * p),
                  blurRadius: 4 + 8 * p,
                  spreadRadius: 3 * p,
                ),
            ],
          ),
          child: child,
        );
      },
      child: ClipOval(
        child: Image.asset(
          'assets/brand/noor.png',
          key: const Key('noor-picture'),
          fit: BoxFit.cover,
        ),
      ),
    ),
  );
}
