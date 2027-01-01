import 'package:eldercare/core/theme/app_colors.dart';
import 'package:eldercare/features/assistant/assistant_view.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

/// Noor's ring (M16): glows while she speaks, pulses gently while she waits
/// for a tap (phone test, 2027-01-01); still with reduce motion.
Future<void> pumpAvatar(
  WidgetTester tester, {
  required bool speaking,
  bool reduceMotion = false,
  int? pulse,
}) => tester.pumpWidget(
  MediaQuery(
    data: MediaQueryData(disableAnimations: reduceMotion),
    child: MaterialApp(
      home: Center(
        child: AssistantAvatar(speaking: speaking, pulse: pulse),
      ),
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

  testWidgets('waiting for a tap: three gentle pulses, then at rest', (
    tester,
  ) async {
    await pumpAvatar(tester, speaking: false, pulse: 0);
    await tester.pump(noorPulseLength ~/ 2);
    expect(ring(tester).boxShadow, isNotEmpty);
    expect(tester.hasRunningAnimations, isTrue);

    await tester.pump(noorPulseLength * noorPulses);
    expect(ring(tester).boxShadow, isEmpty);
    expect(tester.hasRunningAnimations, isFalse);

    // A new pulse value (Home's minute tick) pulses again.
    await pumpAvatar(tester, speaking: false, pulse: 1);
    await tester.pump(noorPulseLength ~/ 2);
    expect(ring(tester).boxShadow, isNotEmpty);
  });

  testWidgets('reduce motion: no pulse while waiting', (tester) async {
    await pumpAvatar(tester, speaking: false, pulse: 0, reduceMotion: true);
    await tester.pump(noorPulseLength ~/ 2);
    expect(ring(tester).boxShadow, isEmpty);
    expect(tester.hasRunningAnimations, isFalse);
  });

  testWidgets('hidden from screen readers', (tester) async {
    final handle = tester.ensureSemantics();
    await pumpAvatar(tester, speaking: false);
    expect(find.bySemanticsLabel(RegExp('.')), findsNothing);
    handle.dispose();
  });
}
