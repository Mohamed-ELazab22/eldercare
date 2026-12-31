import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/auth/session.dart';
import '../../core/text/bidi.dart';
import '../../core/text/names.dart';
import '../../core/theme/app_colors.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../auth/auth_controller.dart';
import '../care/care_widgets.dart' show formatDateTime;
import '../rehab/referral_screen.dart';
import 'notifications_models.dart';
import 'notifications_repository.dart';

/// The bell in the Home app bar, with the number of unread notifications.
///
/// Polling (FR-070): the number is fetched when Home opens, every
/// [pollEvery] while the app is open, and again when the app comes back to
/// the front. Push notifications are a later improvement (backlog).
class NotificationBell extends ConsumerStatefulWidget {
  const NotificationBell({super.key});

  static const pollEvery = Duration(seconds: 60);

  @override
  ConsumerState<NotificationBell> createState() => _NotificationBellState();
}

class _NotificationBellState extends ConsumerState<NotificationBell> {
  Timer? _timer;
  AppLifecycleListener? _lifecycle;

  void _refresh() => ref.invalidate(unreadCountProvider);

  @override
  void initState() {
    super.initState();
    _timer = Timer.periodic(NotificationBell.pollEvery, (_) => _refresh());
    _lifecycle = AppLifecycleListener(onResume: _refresh);
  }

  @override
  void dispose() {
    _timer?.cancel();
    _lifecycle?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    // A failed refresh keeps the last number instead of showing an error.
    final count = ref.watch(unreadCountProvider).value ?? 0;
    return IconButton(
      key: const Key('open-notifications'),
      tooltip: count > 0
          ? l10n.notificationsUnread(count)
          : l10n.notificationsTitle,
      color: AppColors.primary,
      onPressed: () async {
        await context.push('/notifications');
        _refresh();
      },
      icon: Badge(
        key: const Key('unread-badge'),
        isLabelVisible: count > 0,
        label: Text(count > 99 ? '99+' : '$count'),
        child: const Icon(Icons.notifications_outlined),
      ),
    );
  }
}

/// The sentence for one notification, in the app language. [forPatient]: the
/// reader is a patient, so the actor is a doctor or physiotherapist and gets
/// the «د/» / "Dr." title (M16).
String notificationText(
  AppLocalizations l10n,
  AppNotification n, {
  bool forPatient = false,
}) {
  final actor = n.actorName;
  final name = actor == null
      ? null
      : isolatedPart(forPatient ? doctorTitled(l10n, actor) : actor);
  if (name == null) {
    return switch (n.type) {
      'referral_cancelled' => l10n.notifReferralCancelledNoName,
      _ => l10n.notifGeneric,
    };
  }
  return switch (n.type) {
    'invitation_accepted' => l10n.notifInvitationAccepted(name),
    'consent_changed' => l10n.notifConsentChanged(name),
    'relationship_ended' => l10n.notifRelationshipEnded(name),
    'referral_awaiting_consent' => l10n.notifReferralAwaitingConsent(name),
    'referral_received' => l10n.notifReferralReceived(name),
    'referral_accepted' => l10n.notifReferralAccepted(name),
    'referral_rejected' => l10n.notifReferralRejected(name),
    'referral_cancelled' => l10n.notifReferralCancelled(name),
    'referral_completed' => l10n.notifReferralCompleted(name),
    'report_created' => l10n.notifReportCreated(name),
    'instruction_delivered' => l10n.notifInstructionDelivered(name),
    'instruction_updated' => l10n.notifInstructionUpdated(name),
    _ => l10n.notifGeneric,
  };
}

IconData _icon(AppNotification n) => switch (n.referenceType) {
  'referral' => Icons.accessibility_new,
  'instruction' => Icons.description_outlined,
  _ => Icons.groups_outlined,
};

/// The notification center (route /notifications, every role).
class NotificationsScreen extends ConsumerStatefulWidget {
  const NotificationsScreen({super.key});

  @override
  ConsumerState<NotificationsScreen> createState() =>
      _NotificationsScreenState();
}

class _NotificationsScreenState extends ConsumerState<NotificationsScreen> {
  bool _busy = false;

  Future<void> _run(Future<void> Function() action) async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      await action();
    } on Object catch (error) {
      if (mounted) {
        final l10n = AppLocalizations.of(context);
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(errorMessage(l10n, error))));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
      ref.invalidate(notificationsProvider);
      ref.invalidate(unreadCountProvider);
    }
  }

  Future<void> _open(AppNotification n, UserRole role) async {
    final repository = ref.read(notificationsRepositoryProvider);
    if (!n.isRead) {
      await _run(() => repository.setRead(n.id, read: true));
    }
    if (!mounted) return;
    switch (n.referenceType) {
      case 'referral':
        await Navigator.of(context).push(
          MaterialPageRoute<void>(
            builder: (_) => ReferralScreen(referralId: n.referenceId),
          ),
        );
      case 'instruction' when role == UserRole.patient:
        await context.push('/patient/instructions');
      case 'relationship':
        await context.push(
          role == UserRole.patient ? '/patient/care-team' : '/doctor/patients',
        );
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final page = ref.watch(notificationsProvider);
    final auth = ref.watch(authControllerProvider);
    final role = auth is SignedIn ? auth.user.role : UserRole.patient;
    final repository = ref.read(notificationsRepositoryProvider);
    final hasUnread = (page.value?.unreadCount ?? 0) > 0;

    return Scaffold(
      appBar: AppBar(
        title: AppBarTitle(l10n.notificationsTitle),
        actions: [
          if (hasUnread)
            TextButton(
              key: const Key('mark-all-read'),
              style: TextButton.styleFrom(foregroundColor: AppColors.primary),
              onPressed: _busy ? null : () => _run(repository.readAll),
              child: Text(l10n.notificationsMarkAllRead),
            ),
        ],
      ),
      body: SafeArea(
        child: switch (page) {
          AsyncValue(:final value?) =>
            value.items.isEmpty
                ? EmptyState(
                    icon: Icons.notifications_none,
                    message: l10n.notificationsEmpty,
                  )
                : RefreshIndicator(
                    onRefresh: () async {
                      ref.invalidate(notificationsProvider);
                      await ref.read(notificationsProvider.future);
                    },
                    child: ListView.separated(
                      padding: const EdgeInsets.symmetric(vertical: 8),
                      itemCount: value.items.length,
                      separatorBuilder: (_, _) => const Divider(height: 1),
                      itemBuilder: (context, index) {
                        final n = value.items[index];
                        return _NotificationTile(
                          notification: n,
                          forPatient: role == UserRole.patient,
                          onTap: () => _open(n, role),
                          onToggle: () => _run(
                            () => repository.setRead(n.id, read: !n.isRead),
                          ),
                        );
                      },
                    ),
                  ),
          AsyncValue(:final error?) => ErrorView(
            message: errorMessage(l10n, error),
            onRetry: () => ref.invalidate(notificationsProvider),
          ),
          _ => const LoadingView(),
        },
      ),
    );
  }
}

class _NotificationTile extends StatelessWidget {
  const _NotificationTile({
    required this.notification,
    required this.onTap,
    required this.onToggle,
    this.forPatient = false,
  });

  final AppNotification notification;
  final bool forPatient;
  final VoidCallback onTap;
  final VoidCallback onToggle;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final n = notification;
    final unread = !n.isRead;
    return ListTile(
      key: Key('notification-${n.id}'),
      minTileHeight: 72,
      tileColor: unread ? AppColors.soft : null,
      leading: Badge(
        isLabelVisible: unread,
        smallSize: 10,
        child: Icon(_icon(n)),
      ),
      title: Text(
        notificationText(l10n, n, forPatient: forPatient),
        style: TextStyle(fontWeight: unread ? FontWeight.bold : null),
      ),
      subtitle: Text(formatDateTime(context, n.createdAt)),
      onTap: onTap,
      trailing: IconButton(
        key: Key('toggle-read-${n.id}'),
        tooltip: unread
            ? l10n.notificationMarkRead
            : l10n.notificationMarkUnread,
        icon: Icon(
          unread
              ? Icons.mark_email_read_outlined
              : Icons.mark_email_unread_outlined,
        ),
        onPressed: onToggle,
      ),
    );
  }
}
