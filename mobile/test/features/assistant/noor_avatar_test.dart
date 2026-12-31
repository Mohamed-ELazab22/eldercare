import 'package:eldercare/core/theme/app_colors.dart';
import 'package:eldercare/features/assistant/assistant_view.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

/// Noor's ring (M16): glows only while she speaks; still with reduce motion.
Future<void> pumpAvatar(
  WidgetTester tester, {
  required bool speaking,
  bool reduceMotion = false,
}) => tester.pumpWidget(
  MediaQuery(
    data: MediaQueryData(disableAnimations: reduceMotion),
    child: MaterialApp(
      home: Center(child: AssistantAvatar(speaking: speaking)),
    ),
  ),
);

BoxDecoration ring(WidgetTester tester) =>
    tester
            .widget<Container>(find.byKey(const Key('assistant-avatar')))
            .decoration!
        as BoxDecoration;

void main() {
  testWidgets('quiet: the accent ring, no glow', (tester) async {
    await pumpAvatar(tester, speaking: false);
    expect(ring(tester).boxShadow, isEmpty);
    expect((ring(tester).border! as Border).top.color, AppColors.accent);
    expect(find.byKey(const Key('noor-picture')), findsOneWidget);
  });

  testWidgets('speaking: the glow grows and fades', (tester) async {
    await pumpAvatar(tester, speaking: true);
    await tester.pump(const Duration(milliseconds: 100));
    final early = ring(tester).boxShadow!.single.blurRadius;
    await tester.pump(const Duration(milliseconds: 500));
    final later = ring(tester).boxShadow!.single.blurRadius;
    expect(later, isNot(early));
    expect(tester.hasRunningAnimations, isTrue);

    // She stops: the glow goes away and nothing keeps animating.
    await pumpAvatar(tester, speaking: false);
    await tester.pump();
    expect(ring(tester).boxShadow, isEmpty);
    expect(tester.hasRunningAnimations, isFalse);
  });

  testWidgets('reduce motion: a still glow, no animation', (tester) async {
    await pumpAvatar(tester, speaking: true, reduceMotion: true);
    await tester.pump(const Duration(seconds: 1));
    expect(ring(tester).boxShadow, isNotEmpty);
    expect(tester.hasRunningAnimations, isFalse);
  });

  testWidgets('hidden from screen readers', (tester) async {
    final handle = tester.ensureSemantics();
    await pumpAvatar(tester, speaking: false);
    expect(find.bySemanticsLabel(RegExp('.')), findsNothing);
    handle.dispose();
  });
}
