import pandas as pd
import pytest

from preprocessing import LoadData, Regex, clean_text, preprocess, remove_stopwords, tokenize


def test_clean_text_strips_html_urls_punctuation():
    assert clean_text("<p>Hello, World!</p> Visit https://x.com now.") == "hello world visit now"


def test_original_dataframe_helpers():
    df = pd.DataFrame({"text": ["Hello, World!"]})
    assert Regex(LoadData(df))["text"][0] == "hello world"


def test_tokenize_and_stopwords():
    tokens = tokenize("The government announced new policies today.")
    assert "government" in tokens
    assert remove_stopwords(tokens) == ["government", "announced", "policies", "today"]


def test_preprocess_lemmatizes():
    from preprocessing.Lemmatizer import wordnet_available

    if not wordnet_available():
        pytest.skip("NLTK WordNet data not installed (run scripts/setup_nltk.py)")
    out = preprocess("The companies were announcing policies")
    assert "company" in out["lemmas"] and "announce" in out["lemmas"]


def test_lemmatizer_warns_when_wordnet_missing(monkeypatch):
    from nltk.stem import WordNetLemmatizer

    from preprocessing import Lemmatizer

    def missing(self, *args, **kwargs):
        raise LookupError("wordnet")

    Lemmatizer._lemmatizer.cache_clear()
    monkeypatch.setattr(WordNetLemmatizer, "lemmatize", missing)
    try:
        with pytest.warns(RuntimeWarning, match="WordNet"):
            assert Lemmatizer.lemmatize(["companies"]) == ["companies"]
    finally:
        Lemmatizer._lemmatizer.cache_clear()
