import '../../l10n/app_localizations.dart';
import 'bidi.dart';

/// Names with honorifics (M16, item 5; decision D6).
///
/// - A patient: «أ/» in Arabic for men and women; "Mr." or "Mrs." in English
///   from the profile gender, "Mr." when it is empty.
/// - A doctor or physiotherapist: «د/» / "Dr.".
/// - A name that already starts with a title ("Dr. Mona", «د. منى») gets no
///   second one.

/// Titles a typed name may already start with (compared without case).
const _knownTitles = [
  'dr.',
  'dr ',
  'mr.',
  'mr ',
  'mrs.',
  'mrs ',
  'ms.',
  'ms ',
  'د/',
  'د.',
  'د ',
  'دكتور',
  'دكتورة',
  'أ/',
  'أ.',
  'أستاذ',
  'أستاذة',
];

bool hasTitle(String name) {
  final lower = name.trimLeft().toLowerCase();
  return _knownTitles.any(lower.startsWith);
}

/// "Mr. Mahmoud Abdallah" / «أ/ محمود عبد الله».
///
/// The name is a bidi isolate ([isolatedPart]) in every language, so a Latin
/// name inside Arabic text (or an Arabic one inside English) keeps its own
/// order and never pulls the honorific or the punctuation around it.
String patientTitled(AppLocalizations l10n, String name, String? gender) =>
    hasTitle(name)
    ? isolatedPart(name)
    : l10n.patientTitled(
        gender == 'female' ? 'female' : 'male',
        isolatedPart(name),
      );

/// "Dr. Sara" / «د/ سارة». The name is isolated as in [patientTitled].
String doctorTitled(AppLocalizations l10n, String name) =>
    hasTitle(name) ? isolatedPart(name) : l10n.doctorTitled(isolatedPart(name));

/// First words that are not a first name on their own: «عبد الله» and
/// «أبو بكر» are one name.
const _joinedWithNext = {
  'عبد',
  'عبدال',
  'أبو',
  'ابو',
  'abd',
  'abdel',
  'abdul',
  'abu',
  'abo',
};

/// The first name, for the Home greeting ("Mahmoud" from "Mahmoud
/// Abdallah"; «عبد الرحمن» from «عبد الرحمن علي»). A title at the start is kept
/// out; the caller adds the right one.
String firstName(String fullName) {
  var words = fullName.trim().split(RegExp(r'\s+'));
  if (words.length > 1 && hasTitle('${words.first} ')) {
    words = words.sublist(1);
  }
  if (words.isEmpty || words.first.isEmpty) return fullName.trim();
  if (words.length > 1 && _joinedWithNext.contains(words.first.toLowerCase())) {
    return '${words[0]} ${words[1]}';
  }
  return words.first;
}

/// The part of the day for the greeting: morning before 12:00, afternoon
/// until 17:00, evening after. Arabic has only «صباح الخير» and «مساء الخير»,
/// so its afternoon is «مساء الخير» too (in the strings).
String dayPart(DateTime localTime) => localTime.hour < 12
    ? 'morning'
    : localTime.hour < 17
    ? 'afternoon'
    : 'evening';
