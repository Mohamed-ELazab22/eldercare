import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/auth/session.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/widgets/brand.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../profile/patient_gender.dart';
import 'auth_controller.dart';
import 'register_screen.dart' show ConsentBox;

/// M16 (ADR-041): an account made before the consent text agrees once, right
/// after sign-in. Nothing else opens until it does; it can also log out.
class ConsentScreen extends ConsumerStatefulWidget {
  const ConsentScreen({super.key});

  @override
  ConsumerState<ConsentScreen> createState() => _ConsentScreenState();
}

class _ConsentScreenState extends ConsumerState<ConsentScreen> {
  bool _consent = false;
  bool _tried = false;
  bool _busy = false;
  String? _error;

  Future<void> _agree() async {
    setState(() => _tried = true);
    if (!_consent) return;
    final l10n = AppLocalizations.of(context);
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      // On success the router leaves this screen for the role's home.
      await ref.read(authControllerProvider.notifier).acceptConsent();
    } catch (e) {
      if (mounted) setState(() => _error = errorMessage(l10n, e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final auth = ref.watch(authControllerProvider);
    final role = auth is SignedIn ? auth.user.role : UserRole.patient;
    final wording = role == UserRole.patient
        ? (patientGender(ref) == 'female' ? 'patientFemale' : 'patient')
        : 'formal';
    final text = Theme.of(context).textTheme;
    return Scaffold(
      appBar: AppBar(actions: const [LanguageSwitchButton()]),
      body: SafeArea(
        child: ListView(
          padding: AppSpace.screen,
          children: [
            const Align(
              alignment: AlignmentDirectional.centerStart,
              child: BrandHeader(size: 44),
            ),
            const SizedBox(height: 24),
            Text(
              l10n.consentScreenTitle,
              style: text.headlineMedium?.copyWith(fontWeight: FontWeight.bold),
            ),
            const SizedBox(height: 8),
            Text(l10n.consentScreenIntro(wording), style: text.bodyLarge),
            const SizedBox(height: 20),
            ConsentBox(
              value: _consent,
              text: l10n.consentCheckbox(wording),
              onChanged: (v) => setState(() => _consent = v),
              error: _tried && !_consent ? l10n.consentRequired(wording) : null,
            ),
            const SizedBox(height: 16),
            if (_error != null) ...[
              ErrorMessage(_error!),
              const SizedBox(height: 16),
            ],
            SubmitButton(
              key: const Key('consent-agree'),
              label: l10n.consentAgreeButton(wording),
              busy: _busy,
              height: 56,
              onPressed: _agree,
            ),
            const SizedBox(height: 8),
            TextButton(
              key: const Key('consent-logout'),
              onPressed: () =>
                  ref.read(authControllerProvider.notifier).logout(),
              child: Text(l10n.logout),
            ),
          ],
        ),
      ),
    );
  }
}
