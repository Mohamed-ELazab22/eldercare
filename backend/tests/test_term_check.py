"""Numbers and dose times dropped from an AI draft (term_check.py): a warning only."""

import pytest

from app.modules.instructions.term_check import missing_terms

# The phone-test sentence (M7 review, 2026-12-25).
SAID = "كونكور خمسة مللي قرص مرة في اليوم الصبح"


def test_a_dropped_time_word_is_reported():
    # The draft from the phone test: "الصبح" disappeared.
    assert missing_terms(SAID, ["كونكور مرة واحدة في اليوم خمسة ميلي", None]) == ["الصبح"]


def test_a_dropped_number_is_reported():
    draft = ["كونكور مللي قرص مرة في اليوم الصبح"]
    assert missing_terms(SAID, draft) == ["خمسة"]


def test_a_changed_number_is_reported():
    assert missing_terms("اتنين ونص مللي", ["2 مللي"]) == ["اتنين ونص"]


def test_a_clean_draft_has_no_warning():
    # Digits for words, a synonym for the time: nothing is missing.
    assert missing_terms(SAID, ["كونكور 5 ملجم قرص مرة يوميًا صباحًا"]) == []


@pytest.mark.parametrize(
    ("said", "draft"),
    [
        ("اتنين ونص مللي بعد الفطار", "٢٫٥ مللي بعد الإفطار"),
        ("خمسة و عشرين مللي", "25 ملغ"),
        ("خمسة وعشرين مللي", "خمسة وعشرين ملجم"),
        ("ميتين مللي", "مائتين مللي"),
        ("بالليل قبل النوم", "مساءً قبل النوم"),
        ("على الريق", "على الريق"),
        ("Concor 5 mg every morning before meals", "Concor five mg in the morning, before food"),
    ],
)
def test_the_same_meaning_written_differently_is_not_reported(said, draft):
    assert missing_terms(said, [draft]) == []


def test_several_missing_terms_in_the_order_said_without_repeats():
    said = "قرص الصبح وقرص بالليل قبل الأكل خمسة مللي الصبح"
    assert missing_terms(said, ["قرص"]) == ["الصبح", "بالليل", "قبل الأكل", "خمسة"]


def test_the_transcript_spelling_is_reported_without_diacritics():
    assert missing_terms("خمسةٌ مللي", ["مللي"]) == ["خمسة"]


def test_english_words_match_whole_words_only():
    assert missing_terms("take it in the afternoon", ["take it at noon"]) == ["afternoon"]


def test_nothing_said_nothing_reported():
    assert missing_terms("امشي كل يوم", ["امشِ يوميًا"]) == []
