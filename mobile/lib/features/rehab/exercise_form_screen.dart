import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../medications/medications_models.dart';
import '../medications/schedule_editor.dart';
import 'rehab_models.dart';
import 'rehab_repository.dart';

/// Adds an exercise to a plan, or edits one (FR-053). An edit that changes
/// something becomes a new version from now on; past answers keep the
/// version they were given for. Pops with true when saved.
class ExerciseFormScreen extends ConsumerStatefulWidget {
  const ExerciseFormScreen({
    super.key,
    required this.referralId,
    this.exercise,
  });

  final String referralId;
  final Exercise? exercise;

  @override
  ConsumerState<ExerciseFormScreen> createState() => _ExerciseFormScreenState();
}

class _ExerciseFormScreenState extends ConsumerState<ExerciseFormScreen> {
  final _form = GlobalKey<FormState>();
  late final _name = TextEditingController(text: widget.exercise?.name);
  late final _sets = TextEditingController(
    text: '${widget.exercise?.sets ?? 3}',
  );
  late final _reps = TextEditingController(
    text: '${widget.exercise?.repetitions ?? 10}',
  );
  late final _hold = TextEditingController(
    text: widget.exercise?.holdSeconds?.toString() ?? '',
  );
  late final _notes = TextEditingController(text: widget.exercise?.notes);

  // The physiotherapist's phone may be in another zone than the patient, so
  // the form shows no reminder preview (as the doctor's medication form).
  final _today = todayIn(null, DateTime.now());
  late Schedule _schedule =
      widget.exercise?.schedule ??
      Schedule(
        kind: ScheduleKind.fixedTimes,
        times: const ['10:00'],
        startDate: _today,
      );

  bool _triedToSave = false;
  bool _saving = false;
  Object? _error;

  @override
  void dispose() {
    for (final c in [_name, _sets, _reps, _hold, _notes]) {
      c.dispose();
    }
    super.dispose();
  }

  bool get _scheduleChanged =>
      widget.exercise == null ||
      widget.exercise!.schedule.toJson().toString() !=
          _schedule.toJson().toString();

  String? _scheduleProblem(AppLocalizations l10n) =>
      scheduleError(l10n, _schedule, _today, checkEndNotPast: _scheduleChanged);

  String? Function(String?) _number(
    AppLocalizations l10n,
    int max, {
    bool required = true,
  }) => (value) {
    final text = value?.trim() ?? '';
    if (text.isEmpty) return required ? l10n.validationRequired : null;
    final n = int.tryParse(text);
    if (n == null || n < 1 || n > max) return l10n.errorValidation;
    return null;
  };

  Future<void> _save() async {
    final l10n = AppLocalizations.of(context);
    setState(() => _triedToSave = true);
    final valid = _form.currentState!.validate();
    if (!valid || _scheduleProblem(l10n) != null) return;
    setState(() {
      _saving = true;
      _error = null;
    });
    final hold = _hold.text.trim();
    final notes = _notes.text.trim();
    try {
      await ref.read(rehabRepositoryProvider).saveExercise(widget.referralId, {
        'name': _name.text.trim(),
        'sets': int.parse(_sets.text.trim()),
        'repetitions': int.parse(_reps.text.trim()),
        'hold_seconds': hold.isEmpty ? null : int.parse(hold),
        'notes': notes.isEmpty ? null : notes,
        'schedule': _schedule.toJson(),
      }, exerciseId: widget.exercise?.id);
      if (mounted) Navigator.of(context).pop(true);
    } catch (e) {
      if (mounted) setState(() => _error = e);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final digits = [FilteringTextInputFormatter.digitsOnly];
    return Scaffold(
      appBar: AppBar(
        title: AppBarTitle(
          widget.exercise == null ? l10n.addExercise : l10n.editExercise,
        ),
      ),
      body: SafeArea(
        child: Form(
          key: _form,
          child: ListView(
            padding: AppSpace.screen,
            children: [
              TextFormField(
                key: const Key('exercise-name'),
                controller: _name,
                maxLength: 200,
                decoration: InputDecoration(labelText: l10n.exerciseName),
                validator: (v) => (v?.trim().isEmpty ?? true)
                    ? l10n.validationRequired
                    : null,
              ),
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(
                    child: TextFormField(
                      key: const Key('exercise-sets'),
                      controller: _sets,
                      keyboardType: TextInputType.number,
                      inputFormatters: digits,
                      decoration: InputDecoration(labelText: l10n.setsLabel),
                      validator: _number(l10n, 20),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: TextFormField(
                      key: const Key('exercise-reps'),
                      controller: _reps,
                      keyboardType: TextInputType.number,
                      inputFormatters: digits,
                      decoration: InputDecoration(labelText: l10n.repsLabel),
                      validator: _number(l10n, 100),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              TextFormField(
                key: const Key('exercise-hold'),
                controller: _hold,
                keyboardType: TextInputType.number,
                inputFormatters: digits,
                decoration: InputDecoration(labelText: l10n.holdSecondsLabel),
                validator: _number(l10n, 600, required: false),
              ),
              const SizedBox(height: 12),
              TextFormField(
                key: const Key('exercise-notes'),
                controller: _notes,
                maxLength: 2000,
                maxLines: 3,
                decoration: InputDecoration(labelText: l10n.notesLabel),
              ),
              const SizedBox(height: 12),
              ScheduleEditor(
                schedule: _schedule,
                today: _today,
                errorText: _triedToSave ? _scheduleProblem(l10n) : null,
                onChanged: (s) => setState(() => _schedule = s),
              ),
              const SizedBox(height: 24),
              if (_error != null) ...[
                ErrorMessage(errorMessage(l10n, _error!)),
                const SizedBox(height: 12),
              ],
              SubmitButton(
                key: const Key('save-exercise'),
                label: l10n.save,
                busy: _saving,
                onPressed: _save,
              ),
            ],
          ),
        ),
      ),
    );
  }
}
