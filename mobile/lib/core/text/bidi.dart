import 'package:intl/intl.dart' show Bidi;
import 'package:material_ui/material_ui.dart';

/// Keeps a left-to-right piece such as "643 B" or "PDF" in one block inside
/// Arabic text. Without it the number, unit and dots get reordered on screen.
/// Uses the Unicode marks LRI (U+2066) ... PDI (U+2069).
String ltrPart(String value) => '\u2066$value\u2069';

/// Like [ltrPart] but the piece picks its own direction from its first
/// letter, for a file name that may be Arabic or English. FSI (U+2068).
String isolatedPart(String value) => '\u2068$value\u2069';

/// Text that a person typed, such as a medication name or dosage, which may
/// be English inside the Arabic screen or Arabic inside the English one.
///
/// The text is laid out in its own direction, so "5 mg, 1 tablet" is not
/// shown as "mg, 1 tablet 5" in Arabic, but it stays aligned like the rest
/// of the screen (right in Arabic, left in English).
class UserText extends StatelessWidget {
  const UserText(this.text, {super.key, this.style});

  final String text;
  final TextStyle? style;

  @override
  Widget build(BuildContext context) {
    final screenIsRtl = Directionality.of(context) == TextDirection.rtl;
    return Text(
      text,
      style: style,
      textDirection: Bidi.detectRtlDirectionality(text)
          ? TextDirection.rtl
          : TextDirection.ltr,
      textAlign: screenIsRtl ? TextAlign.right : TextAlign.left,
    );
  }
}
