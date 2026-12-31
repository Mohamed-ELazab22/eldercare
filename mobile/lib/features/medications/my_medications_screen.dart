import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/widgets/main_background.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/widgets/app_nav_bar.dart';
import '../../core/api/error_messages.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../auth/auth_controller.dart';
import 'medication_widgets.dart';
import 'medications_models.dart';
import 'medications_repository.dart';
import 'reminder_form_screen.dart';
import 'reminder_setup.dart';
import 'reminder_sync.dart';

/// The patient's "My medications" screen (FR-031): two clearly separate
/// sections, each with its own icon, title and explanation, so a personal
/// reminder is never mistaken for a prescription (BR-006).
///
/// 1. "Prescribed by your doctor": read-only for the patient (BR-005).
/// 2. "My reminders (not prescriptions)": the patient's own reminders.
class MyMedicationsScreen extends ConsumerWidget {
  const MyMedicationsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = AppLocalizations.of(context);
    final auth = ref.watch(authControllerProvider);
    if (auth is! SignedIn) return const SizedBox.shrink();
    final patientId = auth.user.id;
    final medications = ref.watch(medicationsProvider(patientId));
    final reminders = ref.watch(myRemindersProvider);

    Future<void> openForm([PersonalReminder? reminder]) async {
      if (await openReminderForm(context, reminder: reminder)) {
        ref.invalidate(myRemindersProvider);
        // The phone's reminders follow the new or changed schedule.
        await ref.read(reminderSyncProvider.notifier).sync();
      }
    }

    return MainBackground(
      child: Scaffold(
        // M16: shown only when this screen is one of the role's tabs.
        bottomNavigationBar: const AppNavBar(),
        appBar: AppBar(
          title: AppBarTitle(l10n.myMedicationsTitle),
          actions: [
            IconButton(
              key: const Key('reminder-help'),
              tooltip: l10n.reminderHelpTitle,
              onPressed: () => Navigator.of(context).push(
                MaterialPageRoute<void>(
                  builder: (_) => const ReminderHelpScreen(),
                ),
              ),
              icon: const Icon(Icons.help_outline),
            ),
          ],
        ),
        floatingActionButton: FloatingActionButton.extended(
          key: const Key('add-reminder'),
          onPressed: openForm,
          icon: const Icon(Icons.add_alarm),
          label: Text(l10n.addReminderTitle),
        ),
        body: SafeArea(
          child: RefreshIndicator(
            onRefresh: () async {
              ref.invalidate(medicationsProvider(patientId));
              ref.invalidate(myRemindersProvider);
            },
            child: ListView(
              padding: AppSpace.screen,
              children: [
                MedicationSectionHeader(
                  key: const Key('prescribed-section'),
                  icon: prescribedIcon,
                  title: l10n.prescribedSectionTitle,
                  hint: l10n.prescribedSectionHint,
                ),
                ...switch (medications) {
                  AsyncData(:final value) when value.isEmpty => [
                    EmptyState(
                      icon: prescribedIcon,
                      message: l10n.noPrescribedMedications,
                    ),
                  ],
                  AsyncData(:final value) => [
                    for (final medication in value)
                      MedicationCard(
                        key: Key('medication-${medication.id}'),
                        medication: medication,
                      ),
                  ],
                  AsyncError(:final error) => [
                    SectionError(
                      key: const Key('medications-error'),
                      message: errorMessage(l10n, error),
                      onRetry: () =>
                          ref.invalidate(medicationsProvider(patientId)),
                    ),
                  ],
                  _ => [const _SectionLoading()],
                },
                const SizedBox(height: 16),
                const Divider(thickness: 2),
                const SizedBox(height: 8),
                MedicationSectionHeader(
                  key: const Key('reminders-section'),
                  icon: reminderIcon,
                  title: l10n.remindersSectionTitle,
                  hint: l10n.remindersSectionHint,
                ),
                ...switch (reminders) {
                  AsyncData(:final value) when value.isEmpty => [
                    EmptyState(
                      icon: reminderIcon,
                      message: l10n.noPersonalReminders,
                    ),
                  ],
                  AsyncData(:final value) => [
                    for (final reminder in value)
                      ReminderCard(
                        key: Key('reminder-${reminder.id}'),
                        reminder: reminder,
                        onTap: () => openForm(reminder),
                      ),
                  ],
                  AsyncError(:final error) => [
                    SectionError(
                      key: const Key('reminders-error'),
                      message: errorMessage(l10n, error),
                      onRetry: () => ref.invalidate(myRemindersProvider),
                    ),
                  ],
                  _ => [const _SectionLoading()],
                },
                // Room for the add button, so it never covers the last card.
                const SizedBox(height: 80),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _SectionLoading extends StatelessWidget {
  const _SectionLoading();

  @override
  Widget build(BuildContext context) => const Padding(
    padding: EdgeInsets.all(24),
    child: Center(child: CircularProgressIndicator()),
  );
}
