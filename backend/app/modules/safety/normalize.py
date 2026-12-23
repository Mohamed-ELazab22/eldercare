"""Turning a typed medicine name into something comparable (FR-038).

A doctor may type "ماريفان ٥ مجم", "marivan 5mg" or "Co-Tareg 160/12.5". Before fuzzy
matching, a query is split into:
- name words: the brand or generic name, lower case, with Arabic letter forms unified;
- numbers: the strength, if typed ("٥" becomes 5, "160/12.5" becomes 160 and 12.5);
units ("mg", "مجم") and dosage-form words ("tablet", "قلم") are dropped, because they
say nothing about which product it is.

The same function is applied to catalog names, so both sides are compared the same way.
"""

import re
from dataclasses import dataclass

# Arabic letter forms that people type interchangeably.
_ARABIC_LETTERS = str.maketrans(
    {
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "ٱ": "ا",
        "ة": "ه",
        "ى": "ي",
        "ؤ": "و",
        "ئ": "ي",
        "ـ": None,  # tatweel (stretching), purely visual
    }
)
_DIACRITICS = re.compile(r"[\u064b-\u065f\u0670]")  # harakat and the dagger alif
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789.")
_PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")

NUMBER = re.compile(r"\d+(?:\.\d+)?")
# Units and dosage-form words in English and Arabic. Not "sr" or "xr": those are part of
# product names (Natrilix SR), and a typed "XR" must not match a product without it.
_IGNORED_WORDS = frozenset(
    """
    mg mcg µg ug g gm kg ml l iu i.u unit units % mg/ml iu/ml
    tab tabs tablet tablets cap caps capsule capsules syrup susp suspension pen pens
    inj injection amp ampoule amps vial syringe syringes prefilled sachet sachets drops
    f.c fc film coated sugar scored c.tabs c.tab
    مجم ملجم مج ملغ مل جم جرام وحده وحدات ميكروجرام
    قرص اقراص حبه حبوب كبسول كبسوله كبسولات شراب قلم اقلام حقن حقنه امبول امبولات
    نقط فوار اكياس كيس معلق
    """.split()
)
_SEPARATORS = re.compile(r"[\s/+,;:()\[\]\-]+")


@dataclass(frozen=True)
class Normalized:
    words: tuple[str, ...]  # name words only
    numbers: frozenset[float]  # strength numbers

    @property
    def name(self) -> str:
        return " ".join(self.words)


def _unify(text: str) -> str:
    text = text.translate(_ARABIC_DIGITS).translate(_PERSIAN_DIGITS)
    text = _DIACRITICS.sub("", text).translate(_ARABIC_LETTERS)
    return text.lower()


def normalize(text: str) -> Normalized:
    text = _unify(text)
    numbers = frozenset(float(n) for n in NUMBER.findall(text))
    text = NUMBER.sub(" ", text)
    words = []
    for word in _SEPARATORS.split(text):
        word = word.strip(".")
        if word and word not in _IGNORED_WORDS and word.rstrip(".") not in _IGNORED_WORDS:
            words.append(word)
    return Normalized(words=tuple(words), numbers=numbers)


# Common names people type that DDInter lists under another international name. Only the
# whole typed name is replaced; the result is matched against the catalog like any query.
SYNONYMS = {
    "paracetamol": "acetaminophen",
    "باراسيتامول": "acetaminophen",
    "aspirin": "acetylsalicylic acid",
    "اسبرين": "acetylsalicylic acid",
    "glibenclamide": "glyburide",
    "salbutamol": "albuterol",
    "frusemide": "furosemide",
    "adrenaline": "epinephrine",
    "noradrenaline": "norepinephrine",
    "lignocaine": "lidocaine",
    "pethidine": "meperidine",
}
