import 'package:material_ui/material_ui.dart';

import '../../core/text/bidi.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/widgets/brand.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../medications/medication_widgets.dart' show IconLine;

/// The app's version, as in `pubspec.yaml` (a test keeps the two in step).
const appVersion = '0.1.0';

/// DDInter 2.0's site, where the interaction data comes from.
const ddinterUrl = 'https://ddinter2.scbdd.com';

/// What the app is, where its interaction data comes from, and the licences
/// (phone test, 2027-01-01: kept short). DDInter's licence and its terms
/// ("the absence of an interaction does not necessarily mean no interactions
/// exist") are on the licences page (`ddinterLicence` in main.dart).
class AboutScreen extends StatelessWidget {
  const AboutScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(title: AppBarTitle(l10n.aboutTitle)),
      body: SafeArea(
        child: ListView(
          padding: AppSpace.screen,
          children: [
            const Align(
              alignment: AlignmentDirectional.centerStart,
              child: BrandHeader(),
            ),
            const SizedBox(height: 8),
            Text(
              // The number stays left to right in Arabic.
              l10n.aboutVersion(ltrPart(appVersion)),
              key: const Key('about-version'),
              style: theme.textTheme.bodyMedium,
            ),
            const SizedBox(height: 24),
            Text(
              l10n.aboutPrototype,
              key: const Key('about-purpose'),
              style: theme.textTheme.bodyLarge,
            ),
            const SizedBox(height: 24),
            IconLine(
              icon: Icons.source_outlined,
              text: l10n.aboutDdinterLine,
            ),
            IconLine(icon: Icons.public, text: ltrPart(ddinterUrl)),
            const SizedBox(height: 24),
            OutlinedButton.icon(
              key: const Key('open-licences'),
              onPressed: () => showLicensePage(
                context: context,
                applicationName: 'ElderCare',
                applicationVersion: appVersion,
              ),
              icon: const Icon(Icons.description_outlined),
              label: Text(l10n.openLicences),
            ),
          ],
        ),
      ),
    );
  }
}
