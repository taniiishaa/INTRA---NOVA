# ============================================================
# TESTS: NLP PREPROCESSING + INTENT DETECTION
# ============================================================

from backend.nlp.preprocessing import preprocess_text, tokenize
from backend.nlp.intent_detection import (
    detect_intent,
    get_priority_from_intent,
    get_intent_label,
)


def test_preprocess_text_lowercases_and_strips_punctuation():
    result = preprocess_text("I Can't LOGIN!!!")
    assert result == "i cant login"


def test_preprocess_text_collapses_extra_spaces():
    result = preprocess_text("hello    world   ")
    assert result == "hello world"


def test_tokenize_splits_into_words():
    assert tokenize("I forgot my password") == ["i", "forgot", "my", "password"]


def test_detect_intent_login_issue():
    assert detect_intent("I cannot login to my account") == "login_issue"


def test_detect_intent_password_issue():
    assert detect_intent("I forgot my password") == "password_issue"


def test_detect_intent_leave_policy():
    assert detect_intent("How many vacation days do I have?") == "leave_policy"


def test_detect_intent_technical_issue():
    assert detect_intent("My laptop screen is broken") == "technical_issue"


def test_detect_intent_falls_back_to_general_query():
    assert detect_intent("xyz random text with no keywords") == "general_query"


def test_priority_mapping():
    assert get_priority_from_intent("technical_issue") == "High"
    assert get_priority_from_intent("password_issue") == "Medium"
    assert get_priority_from_intent("leave_policy") == "Low"


def test_intent_label_is_human_readable():
    assert get_intent_label("login_issue") == "Login / Access Issue"
