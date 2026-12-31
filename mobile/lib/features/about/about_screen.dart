import 'package:material_ui/material_ui.dart';

import '../../core/theme/app_spacing.dart';
import '../../core/widgets/brand.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../medications/medication_widgets.dart' show IconLine;
import '../safety/safety_result_widgets.dart' show DataSourcesLine;

/// What the app is, where its medicine data comes from (DDInter's licence asks
/// for attribution), and the licences of the packages and the font.
class AboutScreen extends StatelessWidget {
  const AboutScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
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
            const SizedBox(height: 24),
            Text(l10n.aboutPrototype),
            const SizedBox(height: 24),
            Semantics(
              header: true,
              child: Text(
                l10n.aboutDataSources,
                style: Theme.of(context).textTheme.titleMedium,
              ),
            ),
            const SizedBox(height: 8),
            const DataSourcesLine(),
            const IconLine(
              icon: Icons.public,
              text: '\u2066https://ddinter2.scbdd.com\u2069',
            ),
            IconLine(icon: Icons.info_outline, text: l10n.aboutDdinterTerms),
            const SizedBox(height: 24),
            OutlinedButton.icon(
              key: const Key('open-licences'),
              onPressed: () => showLicensePage(
                context: context,
                applicationName: 'ElderCare',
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
