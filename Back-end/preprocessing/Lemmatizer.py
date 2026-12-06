"""Lemmatization with NLTK WordNet.

If the WordNet data is not installed, tokens are returned unchanged and a warning is
logged once, so the missing data is visible instead of silently changing results.
Install it with:  python scripts/setup_nltk.py
"""
import logging
import warnings
from functools import lru_cache

log = logging.getLogger(__name__)

MISSING_WORDNET_MSG = (
    "NLTK WordNet data not found, so lemmatization is skipped (tokens are returned unchanged). "
    "Run `python scripts/setup_nltk.py` from Back-end/ to install it."
)


@lru_cache(maxsize=1)
def _lemmatizer():
    from nltk.stem import WordNetLemmatizer

    lem = WordNetLemmatizer()
    try:
        lem.lemmatize("warmup")  # raises LookupError early if wordnet is missing
    except LookupError:
        warnings.warn(MISSING_WORDNET_MSG, RuntimeWarning, stacklevel=3)
        log.warning(MISSING_WORDNET_MSG)
        return None
    return lem


def wordnet_available() -> bool:
    return _lemmatizer() is not None


def lemmatize(tokens: list[str]) -> list[str]:
    lem = _lemmatizer()
    if lem is None:
        return tokens
    return [lem.lemmatize(lem.lemmatize(t), pos="v") for t in tokens]
