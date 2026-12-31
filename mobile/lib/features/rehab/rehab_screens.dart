import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/widgets/main_background.dart';
import '../../core/api/error_messages.dart';
import '../../core/auth/session.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/widgets/app_nav_bar.dart';
import '../../core/widgets/common.dart';
import '../../core/text/bidi.dart';
import '../../l10n/app_localizations.dart';
import '../auth/auth_controller.dart';
import '../directory/directory_repository.dart';
import '../records/records_repository.dart' show documentsProvider;
import 'referral_screen.dart';
import 'rehab_models.dart';
import 'rehab_repository.dart';
import 'rehab_widgets.dart';

/// A list of referrals; a tap opens the referral.
class ReferralList extends ConsumerWidget {
  const ReferralList({
    super.key,
    required this.referrals,
    required this.onRetry,
    required this.role,
    this.header = const [],
    this.emptyMessage,
  });

  final AsyncValue<List<Referral>> referrals;
  final VoidCallback onRetry;
  final UserRole role;
  final List<Widget> header;

  /// Replaces the default "no referrals" line.
  final String? emptyMessage;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    return switch (referrals) {
      AsyncValue(:final value?) => ListView(
        padding: AppSpace.screen,
        children: [
          ...header,
          if (value.isEmpty)
            EmptyState(
              icon: Icons.accessibility_new,
              message: emptyMessage ?? l10n.rehabEmpty,
            ),
          for (final r in value)
            Card(
              key: Key('referral-${r.id}'),
              margin: const EdgeInsets.only(bottom: AppSpace.cardGap),
              child: ListTile(
                minTileHeight: 72,
                title: Text(_title(l10n, r)),
                subtitle: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    if (r.reason != null)
                      Text(
                        isolatedPart(r.reason!),
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                      ),
                    const SizedBox(height: 4),
                    ReferralStatusChip(r.status),
                  ],
                ),
                trailing: const Icon(Icons.chevron_right),
                onTap: () async {
                  await Navigator.of(context).push(
                    MaterialPageRoute<void>(
                      builder: (_) => ReferralScreen(referralId: r.id),
                    ),
                  );
                  onRetry();
                },
              ),
            ),
        ],
      ),
      AsyncValue(:final error?) => ErrorView(
        message: errorMessage(l10n, error),
        onRetry: onRetry,
      ),
      _ => const LoadingView(),
    };
  }

  String _title(AppLocalizations l10n, Referral r) => switch (role) {
    UserRole.physiotherapist =>
      r.patient?.fullName ??
          (r.view == ReferralView.preview
              ? l10n.newReferral
              : l10n.referralStatusCancelled),
    UserRole.doctor || UserRole.patient =>
      r.physiotherapist == null
          ? l10n.rehabTitle
          : l10n.referralTo(isolatedPart(r.physiotherapist!.fullName)),
  };
}

/// The patient's rehabilitation: their referrals, and today's exercises of
/// an active plan right at the top (route /patient/rehabilitation).
class MyRehabScreen extends ConsumerWidget {
  const MyRehabScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final auth = ref.watch(authControllerProvider);
    if (auth is! SignedIn) return const SizedBox.shrink();
    final provider = patientReferralsProvider(auth.user.id);
    final referrals = ref.watch(provider);
    final active = referrals.value
        ?.where((r) => r.status == ReferralStatus.accepted && r.hasPlan)
        .toList();
    return MainBackground(
      child: Scaffold(
        appBar: AppBar(title: AppBarTitle(l10n.myRehabilitation)),
        bottomNavigationBar: const AppNavBar(),
        body: SafeArea(
          child: RefreshIndicator(
            onRefresh: () async {
              ref.invalidate(occurrencesProvider);
              return ref.refresh(provider.future);
            },
            child: ReferralList(
              referrals: referrals,
              role: UserRole.patient,
              onRetry: () => ref.invalidate(provider),
              header: [
                for (final r in active ?? const <Referral>[])
                  ExerciseAnswers(referralId: r.id, days: 1, canAnswer: true),
                if (active?.isNotEmpty ?? false) const SizedBox(height: 16),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// The physiotherapist's referrals (route /physiotherapist/referrals).
class PhysioReferralsScreen extends ConsumerWidget {
  const PhysioReferralsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    return MainBackground(
      child: Scaffold(
        appBar: AppBar(title: AppBarTitle(l10n.myReferralsTitle)),
        bottomNavigationBar: const AppNavBar(),
        body: SafeArea(
          child: RefreshIndicator(
            onRefresh: () => ref.refresh(myReferralsProvider.future),
            child: ReferralList(
              referrals: ref.watch(myReferralsProvider),
              role: UserRole.physiotherapist,
              onRetry: () => ref.invalidate(myReferralsProvider),
            ),
          ),
        ),
      ),
    );
  }
}

/// The physiotherapist's Patients tab (M16): the accepted referrals, that is
/// the patients they treat now (route /physiotherapist/patients). The same
/// data as the Requests tab, filtered; no new request to the server.
class PhysioPatientsScreen extends ConsumerWidget {
  const PhysioPatientsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final active = ref
        .watch(myReferralsProvider)
        .whenData(
          (all) =>
              all.where((r) => r.status == ReferralStatus.accepted).toList(),
        );
    return MainBackground(
      child: Scaffold(
        appBar: AppBar(title: AppBarTitle(l10n.navPatients)),
        bottomNavigationBar: const AppNavBar(),
        body: SafeArea(
          child: RefreshIndicator(
            onRefresh: () => ref.refresh(myReferralsProvider.future),
            child: ReferralList(
              referrals: active,
              role: UserRole.physiotherapist,
              emptyMessage: l10n.physioPatientsEmpty,
              onRetry: () => ref.invalidate(myReferralsProvider),
            ),
          ),
        ),
      ),
    );
  }
}

/// A doctor's view of one patient's referrals, with "New referral". Opened
/// only with the rehabilitation scope; the backend checks it again.
class PatientRehabScreen extends ConsumerWidget {
  const PatientRehabScreen({
    super.key,
    required this.patientId,
    required this.documentsShared,
  });

  final String patientId;

  /// The patient shares documents with this doctor, so some can be proposed.
  final bool documentsShared;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final provider = patientReferralsProvider(patientId);
    return Scaffold(
      appBar: AppBar(title: AppBarTitle(l10n.rehabTitle)),
      floatingActionButton: FloatingActionButton.extended(
        key: const Key('new-referral'),
        onPressed: () async {
          final sent = await Navigator.of(context).push<bool>(
            MaterialPageRoute(
              builder: (_) => NewReferralScreen(
                patientId: patientId,
                documentsShared: documentsShared,
              ),
            ),
          );
          if (sent == true) ref.invalidate(provider);
        },
        icon: const Icon(Icons.add),
        label: Text(l10n.newReferral),
      ),
      body: SafeArea(
        child: RefreshIndicator(
          onRefresh: () => ref.refresh(provider.future),
          child: ReferralList(
            referrals: ref.watch(provider),
            role: UserRole.doctor,
            onRetry: () => ref.invalidate(provider),
          ),
        ),
      ),
    );
  }
}

/// The doctor writes a referral (FR-047): a physiotherapist from the
/// directory, the reason, optional goals and precautions, and documents to
/// propose. The patient then decides which documents are really shared.
class NewReferralScreen extends ConsumerStatefulWidget {
  const NewReferralScreen({
    super.key,
    required this.patientId,
    required this.documentsShared,
  });

  final String patientId;
  final bool documentsShared;

  @override
  ConsumerState<NewReferralScreen> createState() => _NewReferralScreenState();
}

class _NewReferralScreenState extends ConsumerState<NewReferralScreen> {
  final _form = GlobalKey<FormState>();
  final _reason = TextEditingController();
  final _goals = TextEditingController();
  final _precautions = TextEditingController();
  final _documents = <String>{};
  String? _physio;
  List<PhysiotherapistEntry>? _physios;
  Object? _loadError;
  Object? _error;
  bool _saving = false;
  bool _tried = false;

  @override
  void initState() {
    super.initState();
    _loadPhysios();
  }

  @override
  void dispose() {
    _reason.dispose();
    _goals.dispose();
    _precautions.dispose();
    super.dispose();
  }

  Future<void> _loadPhysios() async {
    setState(() => _loadError = null);
    try {
      final page = await ref.read(directoryRepositoryProvider).search();
      if (mounted) setState(() => _physios = page.items);
    } catch (e) {
      if (mounted) setState(() => _loadError = e);
    }
  }

  Future<void> _send() async {
    setState(() => _tried = true);
    if (!_form.currentState!.validate() || _physio == null) return;
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      await ref
          .read(rehabRepositoryProvider)
          .createReferral(
            widget.patientId,
            physiotherapistId: _physio!,
            reason: _reason.text.trim(),
            goals: _goals.text.trim(),
            precautions: _precautions.text.trim(),
            documentIds: _documents.toList(),
          );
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
    final documents = widget.documentsShared
        ? ref.watch(documentsProvider(widget.patientId))
        : null;
    return Scaffold(
      appBar: AppBar(title: AppBarTitle(l10n.newReferral)),
      body: SafeArea(
        child: Form(
          key: _form,
          child: ListView(
            padding: AppSpace.screen,
            children: [
              Text(
                l10n.choosePhysiotherapist,
                style: Theme.of(context).textTheme.titleMedium,
              ),
              if (_physios == null && _loadError == null)
                const Padding(
                  padding: EdgeInsets.all(16),
                  child: Center(child: CircularProgressIndicator()),
                ),
              if (_loadError != null)
                ErrorView(
                  message: errorMessage(l10n, _loadError!),
                  onRetry: _loadPhysios,
                ),
              if (_physios case final list?) ...[
                if (list.isEmpty) Text(l10n.directoryEmpty),
                RadioGroup<String>(
                  groupValue: _physio,
                  onChanged: (v) => setState(() => _physio = v),
                  child: Column(
                    children: [
                      for (final p in list)
                        RadioListTile<String>(
                          key: Key('physio-${p.userId}'),
                          value: p.userId,
                          title: Text(p.fullName),
                          subtitle: Text(p.demoInstitution),
                        ),
                    ],
                  ),
                ),
                if (_tried && _physio == null)
                  ErrorMessage(l10n.errorPhysiotherapistNotAvailable),
              ],
              const SizedBox(height: 12),
              TextFormField(
                key: const Key('referral-reason'),
                controller: _reason,
                maxLength: 500,
                maxLines: 3,
                decoration: InputDecoration(labelText: l10n.referralReason),
                validator: (v) => (v?.trim().isEmpty ?? true)
                    ? l10n.validationRequired
                    : null,
              ),
              TextFormField(
                key: const Key('referral-goals'),
                controller: _goals,
                maxLength: 2000,
                maxLines: 3,
                decoration: InputDecoration(labelText: l10n.referralGoals),
              ),
              TextFormField(
                key: const Key('referral-precautions'),
                controller: _precautions,
                maxLength: 2000,
                maxLines: 3,
                decoration: InputDecoration(
                  labelText: l10n.referralPrecautions,
                ),
              ),
              if (documents != null) ...[
                const SizedBox(height: 12),
                Text(
                  l10n.proposeDocuments,
                  style: Theme.of(context).textTheme.titleMedium,
                ),
                switch (documents) {
                  AsyncValue(:final value?) => Column(
                    children: [
                      if (value.isEmpty) Text(l10n.noSharedDocuments),
                      for (final d in value)
                        CheckboxListTile(
                          key: Key('propose-doc-${d.id}'),
                          value: _documents.contains(d.id),
                          title: Text(d.title),
                          onChanged: (on) => setState(
                            () => on == true
                                ? _documents.add(d.id)
                                : _documents.remove(d.id),
                          ),
                        ),
                    ],
                  ),
                  AsyncValue(:final error?) => ErrorMessage(
                    errorMessage(l10n, error),
                  ),
                  _ => const LinearProgressIndicator(),
                },
              ],
              const SizedBox(height: 24),
              if (_error != null) ...[
                ErrorMessage(errorMessage(l10n, _error!)),
                const SizedBox(height: 12),
              ],
              SubmitButton(
                key: const Key('send-referral'),
                label: l10n.sendReferral,
                busy: _saving,
                onPressed: _send,
              ),
            ],
          ),
        ),
      ),
    );
  }
}
