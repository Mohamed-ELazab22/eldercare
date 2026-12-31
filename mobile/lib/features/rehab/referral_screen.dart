import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api/api_error.dart';
import '../progress/progress_repository.dart';
import '../progress/progress_screen.dart';
import '../../core/api/error_messages.dart';
import '../../core/auth/session.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/widgets/common.dart';
import '../../core/text/bidi.dart';
import '../../l10n/app_localizations.dart';
import '../auth/auth_controller.dart';
import '../medications/medication_widgets.dart' show ScheduleText, SectionError;
import '../records/document_files.dart';
import '../instructions/instructions_screens.dart';
import 'exercise_form_screen.dart';
import 'rehab_models.dart';
import 'rehab_repository.dart';
import 'rehab_widgets.dart';

/// One referral, for any of the three roles, at the view the backend allows.
///
/// Which buttons appear depends on the role and the referral status (M6 plan,
/// point B). This is only to avoid offering what would be refused: the
/// backend checks every action again and answers 403 or 409.
class ReferralScreen extends ConsumerStatefulWidget {
  const ReferralScreen({super.key, required this.referralId});
  final String referralId;

  @override
  ConsumerState<ReferralScreen> createState() => _ReferralScreenState();
}

class _ReferralScreenState extends ConsumerState<ReferralScreen> {
  bool _busy = false;

  /// Proposed documents the patient unticked before agreeing.
  final _unticked = <String>{};

  String get _id => widget.referralId;

  void _say(String message) => ScaffoldMessenger.of(context)
    ..hideCurrentSnackBar()
    ..showSnackBar(SnackBar(content: Text(message)));

  /// Everything this screen and the lists show about the referral.
  void _refresh() {
    ref
      ..invalidate(referralProvider(_id))
      ..invalidate(planProvider(_id))
      ..invalidate(occurrencesProvider)
      ..invalidate(reportsProvider(_id))
      ..invalidate(patientReferralsProvider)
      ..invalidate(myReferralsProvider);
  }

  Future<void> _run(Future<void> Function(RehabRepository repo) call) async {
    final l10n = AppLocalizations.of(context);
    setState(() => _busy = true);
    try {
      await call(ref.read(rehabRepositoryProvider));
      _refresh();
    } catch (e) {
      if (mounted) _say(errorMessage(l10n, e));
      // A 409 means the referral changed meanwhile: show its new state.
      _refresh();
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _openDocument(SharedDocument document) async {
    final l10n = AppLocalizations.of(context);
    final files = ref.read(documentFilesProvider);
    setState(() => _busy = true);
    try {
      final bytes = await ref
          .read(rehabRepositoryProvider)
          .downloadShared(_id, document.documentId);
      final extension = switch (document.mimeType) {
        'application/pdf' => 'pdf',
        'image/png' => 'png',
        _ => 'jpg',
      };
      final path = await files.saveAs(document.documentId, extension, bytes);
      final shown = await files.open(path, document.mimeType);
      if (!shown) _say(l10n.errorNoViewer);
    } catch (e) {
      if (mounted) _say(errorMessage(l10n, e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final auth = ref.watch(authControllerProvider);
    final referral = ref.watch(referralProvider(_id));
    return Scaffold(
      appBar: AppBar(title: AppBarTitle(l10n.rehabTitle)),
      body: SafeArea(
        child: switch ((auth, referral)) {
          (SignedIn(:final user), AsyncValue(:final value?)) =>
            RefreshIndicator(
              onRefresh: () async {
                _refresh();
                await ref.read(referralProvider(_id).future);
              },
              child: _content(context, user, value),
            ),
          (_, AsyncValue(:final error?)) => ErrorView(
            message: errorMessage(l10n, error),
            onRetry: () => ref.invalidate(referralProvider(_id)),
          ),
          _ => const LoadingView(),
        },
      ),
    );
  }

  Widget _content(BuildContext context, AppUser user, Referral r) {
    final l10n = AppLocalizations.of(context);
    final role = user.role;
    final isPhysio = role == UserRole.physiotherapist;
    final showPlan =
        (r.view == ReferralView.full ||
            r.view == ReferralView.planAndReports) &&
        (r.status == ReferralStatus.accepted ||
            r.status == ReferralStatus.completed ||
            r.hasPlan);
    return ListView(
      padding: AppSpace.screen,
      children: [
        Align(
          alignment: AlignmentDirectional.centerStart,
          child: ReferralStatusChip(r.status),
        ),
        const SizedBox(height: 8),
        if (r.patient case final p? when role != UserRole.patient)
          Text(
            p.age == null
                ? l10n.referralPatient(isolatedPart(p.fullName))
                : l10n.referralPatientAge(isolatedPart(p.fullName), p.age!),
            style: Theme.of(context).textTheme.titleMedium,
          ),
        if (r.doctor case final d? when role != UserRole.doctor)
          Text(l10n.referralFrom(isolatedPart(d.fullName))),
        if (r.physiotherapist case final p? when !isPhysio)
          Text(l10n.referralTo(isolatedPart(p.fullName))),
        const SizedBox(height: 12),
        if (r.view == ReferralView.preview)
          _Note(
            icon: Icons.visibility_outlined,
            text: l10n.referralPreviewNote,
          ),
        if (r.view == ReferralView.reportsOnly)
          _Note(icon: Icons.lock_outline, text: l10n.referralReportsOnlyNote),
        if (r.status == ReferralStatus.completed)
          _Note(
            icon: Icons.check_circle_outline,
            text: l10n.referralCompletedNote,
          ),
        // M8: the physiotherapist's Patient progress (pain and events of
        // this referral) while it is accepted.
        if (isPhysio &&
            r.view == ReferralView.full &&
            r.status == ReferralStatus.accepted)
          Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: OutlinedButton.icon(
              key: const Key('open-progress'),
              icon: const Icon(Icons.insights_outlined),
              label: Text(l10n.progressTitle),
              onPressed: () => Navigator.of(context).push(
                MaterialPageRoute<void>(
                  builder: (_) => PatientProgressScreen(
                    source: ReferralSource(r.id),
                    patientName: r.patient?.fullName,
                  ),
                ),
              ),
            ),
          ),
        LabelledText(l10n.referralReason, r.reason),
        LabelledText(l10n.referralGoals, r.goals),
        LabelledText(l10n.referralPrecautions, r.precautions),
        if (r.rejectionReason != null)
          LabelledText(
            l10n.referralStatusRejected,
            l10n.referralRejectedBecause(isolatedPart(r.rejectionReason!)),
          ),
        if (r.documents != null) ..._documents(context, role, r),
        ..._actions(context, user, r),
        if (showPlan)
          _PlanSection(referral: r, role: role, busy: _busy, run: _run),
        // M7: instructions between the referring doctor and the
        // physiotherapist (FR-050); the patient's own are on their screen.
        if (role != UserRole.patient &&
            (r.view == ReferralView.full ||
                r.view == ReferralView.planAndReports) &&
            (r.status == ReferralStatus.accepted ||
                r.status == ReferralStatus.completed))
          ReferralInstructions(referral: r, user: user),
        if (r.view == ReferralView.reportsOnly || r.hasPlan)
          _ReportsSection(referral: r, user: user, busy: _busy, run: _run),
      ],
    );
  }

  List<Widget> _documents(BuildContext context, UserRole role, Referral r) {
    final l10n = AppLocalizations.of(context);
    final consenting =
        role == UserRole.patient &&
        r.status == ReferralStatus.awaitingPatientConsent;
    final docs = r.documents!;
    return [
      Text(
        consenting ? l10n.consentTitle : l10n.sharedDocuments,
        style: Theme.of(context).textTheme.titleMedium,
      ),
      if (consenting && docs.isNotEmpty) Text(l10n.consentDocumentsHint),
      if (docs.isEmpty) Text(l10n.noSharedDocuments),
      for (final d in docs)
        if (consenting && d.status == 'proposed')
          CheckboxListTile(
            key: Key('consent-doc-${d.documentId}'),
            value: !_unticked.contains(d.documentId),
            title: Text(d.title),
            onChanged: _busy
                ? null
                : (on) => setState(
                    () => on == true
                        ? _unticked.remove(d.documentId)
                        : _unticked.add(d.documentId),
                  ),
          )
        else
          ListTile(
            key: Key('shared-doc-${d.documentId}'),
            leading: Icon(
              d.status == 'active'
                  ? Icons.description_outlined
                  : Icons.block_outlined,
            ),
            title: Text(d.title),
            subtitle: Text(switch (d.status) {
              'active' => l10n.docStatusActive,
              'proposed' => l10n.docStatusProposed,
              _ => l10n.docStatusRevoked,
            }),
            // Only the physiotherapist downloads through the referral; the
            // patient and the doctor have the documents in the records.
            trailing: role == UserRole.physiotherapist && d.status == 'active'
                ? const Icon(Icons.open_in_new)
                : null,
            onTap:
                role == UserRole.physiotherapist &&
                    d.status == 'active' &&
                    !_busy
                ? () => _openDocument(d)
                : null,
          ),
      const SizedBox(height: 12),
    ];
  }

  List<Widget> _actions(BuildContext context, AppUser user, Referral r) {
    final l10n = AppLocalizations.of(context);
    final buttons = <Widget>[];
    Widget big(
      String key,
      String label,
      VoidCallback onPressed, {
      bool outlined = false,
    }) => Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: SizedBox(
        width: double.infinity,
        height: 56,
        child: outlined
            ? OutlinedButton(
                key: Key(key),
                onPressed: _busy ? null : onPressed,
                child: Text(label),
              )
            : FilledButton(
                key: Key(key),
                onPressed: _busy ? null : onPressed,
                child: Text(label),
              ),
      ),
    );

    switch ((user.role, r.status)) {
      case (UserRole.patient, ReferralStatus.awaitingPatientConsent):
        buttons
          ..add(
            big('consent-referral', l10n.consentButton, () {
              final keep = [
                for (final d in r.documents ?? const <SharedDocument>[])
                  if (d.status == 'proposed' &&
                      !_unticked.contains(d.documentId))
                    d.documentId,
              ];
              _run((repo) => repo.consent(_id, keep));
            }),
          )
          ..add(
            big(
              'decline-referral',
              l10n.declineButton,
              () => _run((repo) => repo.act(_id, 'decline')),
              outlined: true,
            ),
          );
      case (UserRole.patient, ReferralStatus.accepted):
        buttons.add(
          big('end-referral', l10n.endRehabButton, () async {
            if (await confirm(
              context,
              l10n.endRehabConfirm,
              l10n.endRehabButton,
            )) {
              await _run((repo) => repo.act(_id, 'end'));
            }
          }, outlined: true),
        );
      case (
            UserRole.doctor,
            ReferralStatus.awaitingPatientConsent || ReferralStatus.pending,
          )
          when r.doctor?.userId == user.id:
        buttons.add(
          big('cancel-referral', l10n.cancelReferralButton, () async {
            if (await confirm(
              context,
              l10n.cancelReferralButton,
              l10n.cancelReferralButton,
            )) {
              await _run((repo) => repo.act(_id, 'cancel'));
            }
          }, outlined: true),
        );
      case (UserRole.physiotherapist, ReferralStatus.pending):
        buttons
          ..add(
            big(
              'accept-referral',
              l10n.acceptButton,
              () => _run((repo) => repo.act(_id, 'accept')),
            ),
          )
          ..add(
            big('reject-referral', l10n.rejectButton, () async {
              final reason = await askText(
                context,
                title: l10n.rejectButton,
                label: l10n.rejectReasonLabel,
              );
              if (reason != null) {
                await _run((repo) => repo.reject(_id, reason));
              }
            }, outlined: true),
          );
      default:
        break;
    }
    return buttons;
  }
}

class _Note extends StatelessWidget {
  const _Note({required this.icon, required this.text});
  final IconData icon;
  final String text;

  @override
  Widget build(BuildContext context) => Card(
    margin: const EdgeInsets.only(bottom: AppSpace.cardGap),
    child: ListTile(leading: Icon(icon), title: Text(text)),
  );
}

typedef _Run = Future<void> Function(
  Future<void> Function(RehabRepository repo) call,
);

class _SectionTitle extends StatelessWidget {
  const _SectionTitle(this.text);
  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(top: 16, bottom: 8),
    child: Text(text, style: Theme.of(context).textTheme.titleLarge),
  );
}

/// The plan, its exercises and the answers (FR-052–FR-055).
class _PlanSection extends ConsumerWidget {
  const _PlanSection({
    required this.referral,
    required this.role,
    required this.busy,
    required this.run,
  });

  final Referral referral;
  final UserRole role;
  final bool busy;
  final _Run run;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final id = referral.id;
    final isPhysio = role == UserRole.physiotherapist;
    final accepted = referral.status == ReferralStatus.accepted;

    if (!referral.hasPlan) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          _SectionTitle(l10n.exercisesTitle),
          Text(l10n.noPlanYet),
          if (isPhysio && accepted) ...[
            const SizedBox(height: 12),
            SizedBox(
              height: 48,
              child: FilledButton.icon(
                key: const Key('create-plan'),
                onPressed: busy
                    ? null
                    : () async {
                        final title = await askText(
                          context,
                          title: l10n.createPlan,
                          label: l10n.planTitleLabel,
                          maxLength: 200,
                          maxLines: 1,
                        );
                        if (title != null) {
                          await run((repo) => repo.createPlan(id, title, null));
                        }
                      },
                icon: const Icon(Icons.add),
                label: Text(l10n.createPlan),
              ),
            ),
          ],
        ],
      );
    }

    final plan = ref.watch(planProvider(id));
    final p = plan.value;
    if (p == null) {
      return plan.hasError
          ? SectionError(
              message: errorMessage(l10n, plan.error!),
              onRetry: () => ref.invalidate(planProvider(id)),
            )
          : const Padding(
              padding: EdgeInsets.all(16),
              child: Center(child: CircularProgressIndicator()),
            );
    }
    final editable = isPhysio && accepted && p.isActive;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _SectionTitle(isolatedPart(p.title)),
        if (p.goals != null) Text(isolatedPart(p.goals!)),
        _SectionTitle(l10n.exercisesTitle),
        for (final e in p.exercises)
          Card(
            key: Key('exercise-${e.id}'),
            margin: const EdgeInsets.only(bottom: AppSpace.cardGap),
            child: Padding(
              padding: AppSpace.card,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(
                    e.isActive
                        ? isolatedPart(e.name)
                        : '${isolatedPart(e.name)} · ${l10n.exerciseEnded}',
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                  Text(
                    exerciseDoseText(
                      l10n,
                      e.sets,
                      e.repetitions,
                      e.holdSeconds,
                    ),
                  ),
                  if (e.notes != null) Text(isolatedPart(e.notes!)),
                  if (e.isActive) ScheduleText(schedule: e.schedule),
                  if (editable && e.isActive)
                    Wrap(
                      spacing: 8,
                      children: [
                        TextButton(
                          key: Key('edit-exercise-${e.id}'),
                          onPressed: busy
                              ? null
                              : () => _openForm(context, ref, exercise: e),
                          child: Text(l10n.editExercise),
                        ),
                        TextButton(
                          key: Key('end-exercise-${e.id}'),
                          onPressed: busy
                              ? null
                              : () async {
                                  if (await confirm(
                                    context,
                                    l10n.endExercise,
                                    l10n.endExercise,
                                  )) {
                                    await run(
                                      (repo) => repo.endExercise(id, e.id),
                                    );
                                  }
                                },
                          child: Text(l10n.endExercise),
                        ),
                      ],
                    ),
                ],
              ),
            ),
          ),
        if (editable) ...[
          SizedBox(
            height: 48,
            child: OutlinedButton.icon(
              key: const Key('add-exercise'),
              onPressed: busy ? null : () => _openForm(context, ref),
              icon: const Icon(Icons.add),
              label: Text(l10n.addExercise),
            ),
          ),
          const SizedBox(height: 12),
          SizedBox(
            height: 48,
            child: FilledButton(
              key: const Key('complete-plan'),
              onPressed: busy
                  ? null
                  : () async {
                      final summary = await askText(
                        context,
                        title: l10n.completePlan,
                        label: l10n.finalSummaryLabel,
                        message: l10n.completePlanConfirm,
                        maxLength: 4000,
                        maxLines: 5,
                        optional: true,
                      );
                      if (summary != null) {
                        await run(
                          (repo) =>
                              repo.completePlan(id, finalSummary: summary),
                        );
                      }
                    },
              child: Text(l10n.completePlan),
            ),
          ),
        ],
        ExerciseAnswers(
          referralId: id,
          // The patient answers today's exercises; the professionals read
          // the last 7 days (FR-055).
          days: role == UserRole.patient ? 1 : 7,
          canAnswer: role == UserRole.patient && accepted && p.isActive,
        ),
      ],
    );
  }

  Future<void> _openForm(
    BuildContext context,
    WidgetRef ref, {
    Exercise? exercise,
  }) async {
    final saved = await Navigator.of(context).push<bool>(
      MaterialPageRoute(
        builder: (_) =>
            ExerciseFormScreen(referralId: referral.id, exercise: exercise),
      ),
    );
    if (saved == true) {
      ref
        ..invalidate(planProvider(referral.id))
        ..invalidate(occurrencesProvider);
    }
  }
}

/// Exercise occurrences of a plan: today with Done / Not done for the
/// patient, or the last 7 days for the professionals.
class ExerciseAnswers extends ConsumerStatefulWidget {
  const ExerciseAnswers({
    super.key,
    required this.referralId,
    required this.days,
    required this.canAnswer,
  });

  final String referralId;
  final int days;
  final bool canAnswer;

  @override
  ConsumerState<ExerciseAnswers> createState() => _ExerciseAnswersState();
}

class _ExerciseAnswersState extends ConsumerState<ExerciseAnswers> {
  bool _saving = false;

  OccurrenceQuery get _query =>
      (referralId: widget.referralId, days: widget.days);

  Future<void> _answer(ExerciseOccurrence o, {required bool done}) async {
    final l10n = AppLocalizations.of(context);
    int? pain;
    Difficulty? difficulty;
    if (done) {
      final ratings = await askRatings(context);
      if (ratings == null) return;
      pain = ratings.pain;
      difficulty = ratings.difficulty;
    }
    setState(() => _saving = true);
    try {
      await ref
          .read(rehabRepositoryProvider)
          .answer(o, done: done, pain: pain, difficulty: difficulty);
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
          ..hideCurrentSnackBar()
          ..showSnackBar(SnackBar(content: Text(errorMessage(l10n, e))));
      }
    } finally {
      ref.invalidate(occurrencesProvider(_query));
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final page = ref.watch(occurrencesProvider(_query));
    final now = DateTime.now();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _SectionTitle(
          widget.days == 1 ? l10n.todayExercises : l10n.answersTitle,
        ),
        switch (page) {
          AsyncValue(:final value?) => Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (widget.days > 1)
                Text(
                  l10n.answersCounts(
                    value.counts['completed'] ?? 0,
                    value.counts['skipped'] ?? 0,
                    value.counts['not_recorded'] ?? 0,
                  ),
                ),
              if (value.items.isEmpty)
                Text(widget.days == 1 ? l10n.noExercisesToday : l10n.noReports),
              // Newest first for the professionals; in time order for today.
              for (final o
                  in widget.days == 1 ? value.items : value.items.reversed)
                OccurrenceTile(
                  occurrence: o,
                  onDone: widget.canAnswer && !_saving && o.canAnswerAt(now)
                      ? () => _answer(o, done: true)
                      : null,
                  onNotDone: widget.canAnswer && !_saving && o.canAnswerAt(now)
                      ? () => _answer(o, done: false)
                      : null,
                ),
            ],
          ),
          AsyncValue(:final error?) => SectionError(
            message: errorMessage(l10n, error),
            onRetry: () => ref.invalidate(occurrencesProvider(_query)),
          ),
          _ => const Padding(
            padding: EdgeInsets.all(16),
            child: Center(child: CircularProgressIndicator()),
          ),
        },
      ],
    );
  }
}

/// Progress reports (FR-056): written and versioned by the physiotherapist,
/// commented by the referring doctor, read by the patient.
class _ReportsSection extends ConsumerWidget {
  const _ReportsSection({
    required this.referral,
    required this.user,
    required this.busy,
    required this.run,
  });

  final Referral referral;
  final AppUser user;
  final bool busy;
  final _Run run;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final id = referral.id;
    final reports = ref.watch(reportsProvider(id));
    final canWrite =
        user.role == UserRole.physiotherapist &&
        referral.status == ReferralStatus.accepted;
    final canComment =
        user.role == UserRole.doctor && referral.doctor?.userId == user.id;

    Future<void> write({Report? report}) async {
      final summary = await askText(
        context,
        title: report == null ? l10n.writeReport : l10n.newVersion,
        label: l10n.reportSummary,
        initial: report?.summary,
        maxLength: 4000,
        maxLines: 6,
      );
      if (summary != null) {
        await run((repo) => repo.saveReport(id, summary, reportId: report?.id));
      }
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _SectionTitle(l10n.reportsTitle),
        switch (reports) {
          AsyncValue(:final value?) => Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (value.isEmpty) Text(l10n.noReports),
              for (final report in value)
                ReportCard(
                  report: report,
                  actions: [
                    if (canWrite && report.reportType == 'progress_note')
                      TextButton(
                        key: Key('new-version-${report.id}'),
                        onPressed: busy ? null : () => write(report: report),
                        child: Text(l10n.newVersion),
                      ),
                    if (canComment)
                      TextButton(
                        key: Key('comment-${report.id}'),
                        onPressed: busy
                            ? null
                            : () async {
                                final body = await askText(
                                  context,
                                  title: l10n.addComment,
                                  label: l10n.commentLabel,
                                  maxLength: 1000,
                                );
                                if (body != null) {
                                  await run(
                                    (repo) => repo.comment(id, report.id, body),
                                  );
                                }
                              },
                        child: Text(l10n.addComment),
                      ),
                  ],
                ),
            ],
          ),
          // A referral that ended before any plan has no reports.
          AsyncValue(error: ApiError(code: 'plan_not_found')) => Text(
            l10n.noReports,
          ),
          AsyncValue(:final error?) => SectionError(
            message: errorMessage(l10n, error),
            onRetry: () => ref.invalidate(reportsProvider(id)),
          ),
          _ => const Padding(
            padding: EdgeInsets.all(16),
            child: Center(child: CircularProgressIndicator()),
          ),
        },
        if (canWrite && referral.hasPlan) ...[
          const SizedBox(height: 8),
          SizedBox(
            height: 48,
            child: OutlinedButton.icon(
              key: const Key('write-report'),
              onPressed: busy ? null : write,
              icon: const Icon(Icons.edit_note),
              label: Text(l10n.writeReport),
            ),
          ),
        ],
      ],
    );
  }
}
