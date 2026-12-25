"""Numbers and dose times that the AI draft may have dropped (warning only, ADR-004).

The LLM can correct a medicine name against the catalog, but nothing checks doses or
times: in the phone test "كونكور خمسة مللي قرص مرة في اليوم الصبح" became a draft without
"الصبح", and nobody was told. missing_terms() compares the transcript with the draft and
returns the transcript words whose meaning is not in the draft:

- numbers, written as digits (Latin or Arabic-Indic) or as words (Egyptian Arabic, Modern
  Standard Arabic, English), compared by value: "خمسة", "5" and "٥" are the same number,
  and "اتنين ونص" is 2.5, the same as "2.5";
- dose times and meal timing (الصبح, بالليل, قبل الأكل, before meals, ...), each with its
  usual synonyms, so "بالليل" in the transcript and "مساءً" in the draft do not warn.

The result is shown to the doctor as a warning. It never changes the draft and never
blocks approval: the doctor decides. It is a word check, not understanding: a number
that is in the draft but in the wrong place, or a time said in an unusual way, is not
caught.
"""

import re

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789.")
_DIACRITICS = re.compile("[\u064b-\u0652\u0640]")  # harakat and tatweel


def _fold(text: str) -> str:
    """The spelling folds the M7 evaluation uses: hamza forms, ة/ه, ى/ي, lower case,
    Arabic-Indic digits as Latin digits. Every fold keeps the length, so a position in
    the folded text is the same position in the text it came from."""
    text = text.translate(_ARABIC_DIGITS)
    text = re.sub("[أإآ]", "ا", text).replace("ة", "ه").replace("ى", "ي")
    return text.lower()


# Number words, in normalized spelling (ة written ه, no hamza on alif).
_WORDS: dict[str, float] = {}
for _value, _spellings in {
    0: "صفر zero",
    0.25: "ربع quarter",
    0.5: "نص نصف half",
    1: "واحد واحده one",
    2: "اتنين اثنين اثنان اتنان مرتين two twice",
    3: "تلاته ثلاثه تلات ثلاث three",
    4: "اربعه اربع four",
    5: "خمسه خمس five",
    6: "سته ست six",
    7: "سبعه سبع seven",
    8: "تمانيه ثمانيه تمان ثمان eight",
    9: "تسعه تسع nine",
    10: "عشره عشر ten",
    11: "حداشر eleven",
    12: "اتناشر twelve",
    15: "خمستاشر fifteen",
    20: "عشرين twenty",
    30: "تلاتين ثلاثين thirty",
    40: "اربعين forty",
    50: "خمسين fifty",
    60: "ستين sixty",
    70: "سبعين seventy",
    80: "تمانين ثمانين eighty",
    90: "تسعين ninety",
    100: "ميه مائه مئه hundred",
    200: "ميتين مائتين مئتين",
    300: "تلتميه ثلاثمائه ثلاثميه",
    400: "ربعميه اربعمائه اربعميه",
    500: "خمسميه خمسمائه خمسمايه",
    1000: "الف thousand",
}.items():
    for _word in _spellings.split():
        _WORDS[_word] = float(_value)

_DIGITS = re.compile(r"\d+(?:[.,]\d+)?")
_TOKEN = re.compile(r"\d+(?:[.,]\d+)?|\w+")


def _word_value(token: str) -> tuple[float, bool] | None:
    """(value, joined by "و") for a number word, allowing a leading و (and), ب (with) or
    ال (the): "ونص", "بنص", "الخمسه". None for any other word."""
    if token in _WORDS:
        return _WORDS[token], False
    if token.startswith("و") and token[1:] in _WORDS:
        return _WORDS[token[1:]], True
    for prefix in ("ب", "ال", "بال"):
        if token.startswith(prefix) and token[len(prefix) :] in _WORDS:
            return _WORDS[token[len(prefix) :]], False
    return None


def _numbers(text: str) -> list[tuple[float, int, int]]:
    """Every number in the (folded) text as (value, start, end). Number words joined by
    "و" are added up, as Arabic says them: "خمسه وعشرين" is 25, "اتنين ونص" and
    "2 ونص" are 2.5."""
    found: list[tuple[float, int, int]] = []
    tokens = list(_TOKEN.finditer(text))
    i = 0
    while i < len(tokens):
        token = tokens[i].group()
        if _DIGITS.fullmatch(token):
            value: float | None = float(token.replace(",", "."))
        else:
            word = _word_value(token)
            value = word[0] if word else None
        if value is None:
            i += 1
            continue
        start, end = tokens[i].span()
        i += 1
        while i < len(tokens):
            # "و" written apart ("خمسه و عشرين") joins like "وعشرين".
            apart = tokens[i].group() == "و" and i + 1 < len(tokens)
            nxt = _word_value(tokens[i + 1].group() if apart else tokens[i].group())
            if nxt is None or not (nxt[1] or apart):
                break
            i += 1 if apart else 0
            value += nxt[0]
            end = tokens[i].end()
            i += 1
        found.append((value, start, end))
    return found


# Dose times and meal timing; a group is "said" when any of its phrases is in the text.
# Phrases are folded (see _fold) and matched inside words, so "الصبح" also finds
# "والصبح" and "الليل" finds "بالليل".
_TIME_GROUPS: tuple[tuple[str, ...], ...] = (
    ("الصبح", "الصباح", "صباحا", "morning"),
    ("الظهر", "ظهرا", "noon", "midday"),
    ("العصر", "afternoon"),
    ("الليل", "ليلا", "مساء", "المسا", "night", "evening"),
    ("قبل الاكل", "قبل الطعام", "قبل الوجبات", "before meals", "before food", "before eating"),
    ("بعد الاكل", "بعد الطعام", "بعد الوجبات", "after meals", "after food", "after eating"),
    ("قبل النوم", "before sleep", "before bed", "at bedtime", "bedtime"),
    ("على الريق", "علي الريق", "empty stomach"),
    ("قبل الفطار", "قبل الافطار", "before breakfast"),
    ("بعد الفطار", "بعد الافطار", "after breakfast"),
    ("قبل الغدا", "before lunch"),
    ("بعد الغدا", "after lunch"),
    ("قبل العشا", "before dinner"),
    ("بعد العشا", "after dinner"),
)


def _find(phrase: str, text: str) -> int:
    """Where the phrase is in the text, or -1. English phrases match whole words only
    ("noon" is not in "afternoon"); Arabic ones also inside a word ("بالليل")."""
    if phrase.isascii():
        found = re.search(rf"\b{re.escape(phrase)}\b", text)
        return found.start() if found else -1
    return text.find(phrase)


def _phrase_in(phrase: str, text: str) -> bool:
    return _find(phrase, text) >= 0


def missing_terms(transcript: str, draft_fields: list[str | None]) -> list[str]:
    """Transcript words (numbers, dose times) whose meaning is not in the draft, as the
    transcript wrote them (without diacritics), in the order they were said, without
    repeats. Empty when nothing is missing."""
    plain = _DIACRITICS.sub("", transcript)
    said = _fold(plain)
    draft = _fold(_DIACRITICS.sub("", " ".join(f for f in draft_fields if f)))
    missing: list[tuple[int, int]] = []

    draft_values = {value for value, _, _ in _numbers(draft)}
    for value, start, end in _numbers(said):
        if value not in draft_values:
            missing.append((start, end))

    for group in _TIME_GROUPS:
        heard = [p for p in group if _phrase_in(p, said)]
        if heard and not any(_phrase_in(p, draft) for p in group):
            start = min(_find(p, said) for p in heard)
            phrase = next(p for p in heard if _find(p, said) == start)
            end = start + len(phrase)
            # Report the whole word: "بالليل", not the "الليل" found inside it.
            while start > 0 and said[start - 1].isalnum():
                start -= 1
            while end < len(said) and said[end].isalnum():
                end += 1
            missing.append((start, end))

    result: list[str] = []
    for start, end in sorted(missing):
        words = plain[start:end]
        if words not in result:
            result.append(words)
    return result
