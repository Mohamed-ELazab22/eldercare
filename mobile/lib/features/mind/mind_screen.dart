import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

import '../../core/theme/app_colors.dart';
import '../../l10n/app_localizations.dart';
import '../assistant/read_aloud.dart';
import 'mind_card.dart' show mindGender;
import 'mind_content.dart';
import 'mind_repository.dart';

/// Today's mind exercise (M13, ADR-039): four short games of our own.
///
/// The rules that shape this screen:
/// - Never tell the patient they did badly: no score, no number, no red, no
///   ✗. A wrong pick only shows the right answer, calmly; every session ends
///   with the same encouragement.
/// - No timers and no hurry; the patient can leave at any point (games
///   finished so far are saved).
/// - Every step has "Read aloud" (M12); the Arabic is Egyptian colloquial.
class MindScreen extends ConsumerStatefulWidget {
  const MindScreen({super.key});

  @override
  ConsumerState<MindScreen> createState() => _MindScreenState();
}

enum _Step {
  intro,
  remember,
  money,
  recall,
  pairs,
  calendarDay,
  calendarDate,
  end,
}

class _MindScreenState extends ConsumerState<MindScreen> {
  late final MindDay _day = MindDay.forDate(ref.read(mindClockProvider)());
  List<_Step>? _steps;
  var _index = 0;

  // Results of the counted games, sent when each game ends.
  var _moneyQuestion = 0;
  var _moneyRight = 0;

  /// The order of today's steps, leaving out games already done today.
  /// The shopping list is remembered before the money game and recalled after
  /// it, so there is a short gap between the two.
  List<_Step> _plan(Set<MindGame> done) => [
    _Step.intro,
    if (!done.contains(MindGame.shoppingList)) _Step.remember,
    if (!done.contains(MindGame.money)) _Step.money,
    if (!done.contains(MindGame.shoppingList)) _Step.recall,
    if (!done.contains(MindGame.pairs)) _Step.pairs,
    if (!done.contains(MindGame.calendar)) ...[
      _Step.calendarDay,
      _Step.calendarDate,
    ],
    _Step.end,
  ];

  void _next() => setState(() => _index++);

  /// Saves one finished game. Best effort: a failed save never interrupts
  /// the patient (this is engagement data, not a record they must keep).
  Future<void> _save(MindGame game, {int? correct}) async {
    try {
      await ref.read(mindRepositoryProvider).save(game, correct: correct);
    } catch (_) {
      // Not saved; nothing to show the patient.
    }
    if (mounted) ref.invalidate(mindTodayProvider);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    _steps ??= switch (ref.watch(mindTodayProvider)) {
      AsyncValue(:final value?) => _plan(value.done),
      AsyncValue(hasError: true) => _plan(const {}),
      _ => null,
    };
    final steps = _steps;
    return Scaffold(
      appBar: AppBar(title: Text(l10n.mindTitle)),
      body: SafeArea(
        child: steps == null
            ? const Center(child: CircularProgressIndicator())
            : ListView(
                key: ValueKey(_index),
                padding: const EdgeInsets.all(24),
                children: [_body(context, steps[_index])],
              ),
      ),
    );
  }

  Widget _body(BuildContext context, _Step step) {
    final l10n = AppLocalizations.of(context);
    final gender = mindGender(ref);
    final ar = l10n.localeName == 'ar';
    String item(MarketItem i) => ar ? i.ar : i.en;
    final join = ar ? '، ' : ', ';
    switch (step) {
      case _Step.intro:
        return _Page(
          id: 'intro',
          title: l10n.mindIntro(gender),
          button: _BigButton('mind-start', l10n.mindStart, _next),
        );
      case _Step.remember:
        return _Page(
          id: 'remember',
          title: l10n.mindRememberTitle(gender),
          spoken: _day.shoppingList.map(item).join(join),
          button: _BigButton(
            'mind-remembered',
            l10n.mindRememberDone(gender),
            _next,
          ),
          content: Wrap(
            spacing: 12,
            runSpacing: 12,
            children: [
              for (final i in _day.shoppingList)
                Chip(
                  key: Key('remember-${i.en}'),
                  backgroundColor: AppColors.softSage,
                  label: Text(item(i), style: const TextStyle(fontSize: 22)),
                ),
            ],
          ),
        );
      case _Step.money:
        final q = _day.money[_moneyQuestion];
        final question = l10n.mindMoneyQuestion(gender, q.have, q.price);
        return _ChoiceQuestion(
          key: ValueKey('money-$_moneyQuestion'),
          id: 'money-$_moneyQuestion',
          heading: l10n.mindMoneyTitle,
          question: question,
          options: [for (final o in q.options) l10n.mindPounds(o)],
          right: q.options.indexOf(q.answer),
          onDone: (right) {
            if (right) _moneyRight++;
            if (_moneyQuestion < _day.money.length - 1) {
              setState(() => _moneyQuestion++);
            } else {
              unawaited(_save(MindGame.money, correct: _moneyRight));
              _next();
            }
          },
        );
      case _Step.recall:
        return _Recall(
          day: _day,
          itemName: item,
          join: join,
          onDone: (correct) {
            unawaited(_save(MindGame.shoppingList, correct: correct));
            _next();
          },
        );
      case _Step.pairs:
        return _Pairs(
          faces: _day.pairs,
          onDone: () {
            unawaited(_save(MindGame.pairs));
            _next();
          },
        );
      case _Step.calendarDay:
        final c = _day.calendar;
        final weekday = DateFormat.EEEE(l10n.localeName);
        return _ChoiceQuestion(
          key: const ValueKey('calendar-day'),
          id: 'calendar-day',
          heading: l10n.mindCalendarDayTitle,
          options: [for (final d in c.dayOptions) weekday.format(d)],
          right: c.dayOptions.indexOf(c.today),
          onDone: (_) => _next(),
        );
      case _Step.calendarDate:
        final c = _day.calendar;
        final date = DateFormat.MMMMd(l10n.localeName);
        final full = DateFormat.MMMMEEEEd(l10n.localeName).format(c.today);
        return _ChoiceQuestion(
          key: const ValueKey('calendar-date'),
          id: 'calendar-date',
          heading: l10n.mindCalendarDateTitle,
          options: [for (final d in c.dateOptions) date.format(d)],
          right: c.dateOptions.indexOf(c.today),
          // Whatever was picked, today's full date is shown kindly.
          afterAnswer: (_) => l10n.mindCalendarToday(full),
          onDone: (_) {
            unawaited(_save(MindGame.calendar));
            _next();
          },
        );
      case _Step.end:
        return _Page(
          id: 'end',
          title: l10n.mindEndTitle(gender),
          icon: Icons.emoji_events_outlined,
          button: _BigButton(
            'mind-home',
            l10n.mindEndHome,
            () => context.canPop() ? context.pop() : context.go('/'),
          ),
        );
    }
  }
}

/// A title (read aloud with [spoken]), optional content, and one big button.
class _Page extends StatelessWidget {
  const _Page({
    required this.id,
    required this.title,
    this.spoken = '',
    this.content,
    this.button,
    this.icon,
  });

  final String id;
  final String title;
  final String spoken;
  final Widget? content;
  final Widget? button;
  final IconData? icon;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      if (icon != null) Icon(icon, size: 64, color: AppColors.forestGreen),
      Text(
        title,
        key: Key('mind-title-$id'),
        style: Theme.of(context).textTheme.headlineSmall,
      ),
      ReadAloudButton(
        id: 'mind-$id',
        parts: [
          // "Read aloud" reads a heading, then the text: the page name
          // heads a page that is only a title.
          spoken.isEmpty
              ? (label: AppLocalizations.of(context).mindTitle, text: title)
              : (label: title, text: spoken),
        ],
      ),
      if (content != null) ...[const SizedBox(height: 24), content!],
      if (button != null) ...[const SizedBox(height: 32), button!],
    ],
  );
}

class _BigButton extends StatelessWidget {
  const _BigButton(this.id, this.label, this.onPressed);

  final String id;
  final String label;
  final VoidCallback? onPressed;

  @override
  Widget build(BuildContext context) => ConstrainedBox(
    constraints: const BoxConstraints(minHeight: 56),
    child: FilledButton(
      key: Key(id),
      onPressed: onPressed,
      child: Text(label, style: const TextStyle(fontSize: 20)),
    ),
  );
}

/// The look of a choice after answering: the right one is marked in green
/// with a tick; nothing is ever marked red or crossed out.
ButtonStyle _choiceStyle({required bool marked}) => OutlinedButton.styleFrom(
  minimumSize: const Size.fromHeight(64),
  backgroundColor: marked ? AppColors.softSage : null,
  foregroundColor: AppColors.darkText,
  side: BorderSide(
    color: marked ? AppColors.forestGreen : AppColors.darkText,
    width: marked ? 3 : 1,
  ),
  textStyle: const TextStyle(fontSize: 20),
);

/// One question with three big choices. After a pick, the right choice is
/// marked and a calm line follows: "Well done!" or "The answer: …".
class _ChoiceQuestion extends ConsumerStatefulWidget {
  const _ChoiceQuestion({
    super.key,
    required this.id,
    required this.heading,
    this.question,
    required this.options,
    required this.right,
    required this.onDone,
    this.afterAnswer,
  });

  final String id;
  final String heading;
  final String? question;
  final List<String> options;
  final int right;
  final ValueChanged<bool> onDone;

  /// Replaces the line shown after answering (the calendar shows the date).
  final String Function(bool right)? afterAnswer;

  @override
  ConsumerState<_ChoiceQuestion> createState() => _ChoiceQuestionState();
}

class _ChoiceQuestionState extends ConsumerState<_ChoiceQuestion> {
  int? _picked;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final gender = mindGender(ref);
    final answered = _picked != null;
    final right = _picked == widget.right;
    final line = !answered
        ? null
        : widget.afterAnswer?.call(right) ??
              (right
                  ? l10n.mindRight(gender)
                  : l10n.mindAnswerWas(widget.options[widget.right]));
    final join = l10n.localeName == 'ar' ? '، ' : ', ';
    return _Page(
      id: widget.id,
      title: widget.heading,
      spoken: [
        if (widget.question != null) widget.question!,
        widget.options.join(join),
      ].join(' '),
      content: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (widget.question != null) ...[
            Text(
              widget.question!,
              key: Key('mind-question-${widget.id}'),
              style: const TextStyle(fontSize: 22),
            ),
            const SizedBox(height: 16),
          ],
          for (final (i, option) in widget.options.indexed) ...[
            OutlinedButton.icon(
              key: Key('choice-${widget.id}-$i'),
              style: _choiceStyle(marked: answered && i == widget.right),
              onPressed: answered ? () {} : () => setState(() => _picked = i),
              icon: answered && i == widget.right
                  ? const Icon(Icons.check, color: AppColors.forestGreen)
                  : const SizedBox.shrink(),
              label: Text(option),
            ),
            const SizedBox(height: 12),
          ],
          if (line != null) ...[
            const SizedBox(height: 8),
            Text(
              line,
              key: Key('mind-line-${widget.id}'),
              style: const TextStyle(
                fontSize: 20,
                color: AppColors.forestGreen,
              ),
            ),
          ],
        ],
      ),
      button: answered
          ? _BigButton('mind-next-${widget.id}', l10n.mindNext, () {
              widget.onDone(right);
            })
          : null,
    );
  }
}

/// Pick the 4 list items from 8. Afterwards the list is shown, all in green.
class _Recall extends ConsumerStatefulWidget {
  const _Recall({
    required this.day,
    required this.itemName,
    required this.join,
    required this.onDone,
  });

  final MindDay day;
  final String Function(MarketItem) itemName;
  final String join;
  final ValueChanged<int> onDone;

  @override
  ConsumerState<_Recall> createState() => _RecallState();
}

class _RecallState extends ConsumerState<_Recall> {
  final _picked = <MarketItem>{};
  var _shown = false;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final gender = mindGender(ref);
    final list = widget.day.shoppingList;
    final title = l10n.mindRecallTitle(gender);
    return _Page(
      id: 'recall',
      title: title,
      spoken: widget.day.shoppingGrid.map(widget.itemName).join(widget.join),
      content: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Wrap(
            spacing: 12,
            runSpacing: 12,
            children: [
              for (final i in widget.day.shoppingGrid)
                FilterChip(
                  key: Key('recall-${i.en}'),
                  label: Text(
                    widget.itemName(i),
                    style: const TextStyle(fontSize: 22),
                  ),
                  // After "Done", the list items are marked; nothing else is.
                  selected: _shown ? list.contains(i) : _picked.contains(i),
                  selectedColor: AppColors.softSage,
                  checkmarkColor: AppColors.forestGreen,
                  onSelected: _shown
                      ? null
                      : (on) => setState(() {
                          if (!on) {
                            _picked.remove(i);
                          } else if (_picked.length < shoppingListSize) {
                            _picked.add(i);
                          }
                        }),
                ),
            ],
          ),
          if (_shown) ...[
            const SizedBox(height: 16),
            Text(
              l10n.mindRecallList(list.map(widget.itemName).join(widget.join)),
              key: const Key('mind-recall-list'),
              style: const TextStyle(
                fontSize: 20,
                color: AppColors.forestGreen,
              ),
            ),
          ],
        ],
      ),
      button: _shown
          ? _BigButton('mind-next-recall', l10n.mindNext, () {
              widget.onDone(shoppingCorrect(list, _picked));
            })
          : _BigButton(
              'mind-recall-done',
              l10n.mindRecallDone(gender),
              _picked.isEmpty ? null : () => setState(() => _shown = true),
            ),
    );
  }
}

const _pictureIcons = <String, IconData>{
  'sun': Icons.wb_sunny_outlined,
  'flower': Icons.local_florist_outlined,
  'house': Icons.home_outlined,
  'cup': Icons.coffee_outlined,
  'tree': Icons.park_outlined,
  'moon': Icons.nightlight_outlined,
};

/// Match the pairs: unlimited tries, no timer. Two cards that do not match
/// stay open until the next tap, then turn back quietly.
class _Pairs extends ConsumerStatefulWidget {
  const _Pairs({required this.faces, required this.onDone});

  final List<int> faces;
  final VoidCallback onDone;

  @override
  ConsumerState<_Pairs> createState() => _PairsState();
}

class _PairsState extends ConsumerState<_Pairs> {
  final _matched = <int>{};
  final _open = <int>[];

  bool get _finished => _matched.length == widget.faces.length;

  void _tap(int i) => setState(() {
    if (_open.length == 2) _open.clear();
    _open.add(i);
    if (_open.length == 2 && widget.faces[_open[0]] == widget.faces[_open[1]]) {
      _matched.addAll(_open);
      _open.clear();
    }
  });

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final gender = mindGender(ref);
    return _Page(
      id: 'pairs',
      title: l10n.mindPairsTitle(gender),
      spoken: l10n.mindPairsHint(gender),
      content: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            l10n.mindPairsHint(gender),
            style: const TextStyle(fontSize: 18),
          ),
          const SizedBox(height: 16),
          GridView.count(
            crossAxisCount: 2,
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            mainAxisSpacing: 12,
            crossAxisSpacing: 12,
            childAspectRatio: 1.6,
            children: [
              for (final (i, face) in widget.faces.indexed)
                _PairCard(
                  key: Key('pair-$i'),
                  number: i + 1,
                  picture: pairCards[face],
                  open: _matched.contains(i) || _open.contains(i),
                  matched: _matched.contains(i),
                  // A found pair stays open; the one card just turned
                  // waits for its partner. After a mismatch, any card
                  // (one of the two included) can be tapped to go on.
                  onTap:
                      _matched.contains(i) ||
                          (_open.length == 1 && _open.contains(i))
                      ? null
                      : () => _tap(i),
                ),
            ],
          ),
          if (_finished) ...[
            const SizedBox(height: 16),
            Text(
              l10n.mindPairsDone(gender),
              key: const Key('mind-pairs-done'),
              style: const TextStyle(
                fontSize: 20,
                color: AppColors.forestGreen,
              ),
            ),
          ],
        ],
      ),
      button: _finished
          ? _BigButton('mind-next-pairs', l10n.mindNext, widget.onDone)
          : null,
    );
  }
}

class _PairCard extends StatelessWidget {
  const _PairCard({
    super.key,
    required this.number,
    required this.picture,
    required this.open,
    required this.matched,
    required this.onTap,
  });

  final int number;
  final String picture;
  final bool open;
  final bool matched;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final label = open
        ? '${l10n.mindPairsCard(number)}, ${l10n.mindPicture(picture)}'
        : l10n.mindPairsCard(number);
    return Semantics(
      button: true,
      label: label,
      excludeSemantics: true,
      child: Material(
        color: open ? AppColors.white : AppColors.softSage,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(12),
          side: BorderSide(
            color: AppColors.forestGreen,
            width: matched ? 3 : 1,
          ),
        ),
        child: InkWell(
          borderRadius: BorderRadius.circular(12),
          onTap: onTap,
          child: Center(
            child: open
                ? Icon(
                    _pictureIcons[picture],
                    size: 48,
                    color: AppColors.forestGreen,
                  )
                : const SizedBox.shrink(),
          ),
        ),
      ),
    );
  }
}
