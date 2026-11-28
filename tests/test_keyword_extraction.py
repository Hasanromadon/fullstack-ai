from libs.enterprise_guardrails.nlp.stopwords import extract_keywords


def test_trailing_punctuation_does_not_drop_the_last_keyword():
    assert extract_keywords("Kabupaten Subang?") == "kabupaten subang"
    assert "subang" in extract_keywords("UMK Subang, 2026!").split()


def test_plain_questions_still_yield_content_keywords():
    kw = extract_keywords("Berapa hari jatah cuti tahunan saya?")
    assert "cuti" in kw.split() and "tahunan" in kw.split()
